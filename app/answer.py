"""Answer generation: the refusal check, the prompt with numbered sources, and citation mapping (D20, D21).

The model is told to cite sources as [1], [2]. Citations in the response are built from those numbers by this
module, never from file names the model writes, and a number that was not given as a source is dropped."""
from __future__ import annotations

import re

from .chunking import nearest
from .mistral import Mistral
from .models import Citation, QueryResponse, RetrievedChunk, Usage
from .settings import Settings
from .store import Store
from .tokenizer import stem, tokenize

NO_ANSWER = "INSUFFICIENT_EVIDENCE"
REFUSAL_TEXT = "I can't answer that from the documents provided: there is insufficient evidence in them."

SYSTEM_PROMPT = f"""You answer questions using only the numbered sources below, which are passages from the user's documents.
Rules:
- Use only facts stated in the sources. Do not use outside knowledge, and do not guess.
- After every claim, cite the source number in square brackets, like [1]. Use several, like [1][3], when needed.
- If sources disagree, for example two editions of a form, state both values and say which source each comes from.
- Give amounts, dates and clause numbers exactly as the sources write them.
- If the sources do not contain the answer, reply with exactly {NO_ANSWER} and nothing else.
- Keep the answer short and direct."""


# Question filler. Words like these say nothing about whether the documents hold the answer.
FILLER = set("a an and are as at be by can could did do does for from has have how i if in is it its me much many my "
             "of on or should so than that the their there this to us was we were what when where which who whom "
             "whose why will with would you your".split())
FILLER |= {stem(word) for word in FILLER}  # question terms arrive stemmed


def keyword_coverage(store: Store, question: str, text: str) -> float:
    """Share of the question's weight (idf) whose terms appear in `text`. Terms the index has never seen count fully."""
    terms = {t for t in tokenize(question) if t not in FILLER}
    if not terms:
        return 0.0
    bm25 = store.bm25
    unseen = float(max(bm25.idf.max(), 1.0)) if len(bm25.idf) else 1.0
    have = set(tokenize(text))
    total = found = 0.0
    for term in terms:
        t = bm25.vocab.get(term)
        weight = unseen if t is None else float(bm25.idf[t])
        total += weight
        if term in have:
            found += weight
    return found / total if total else 0.0


def evidence_note(store: Store, question: str, hits: list[RetrievedChunk], settings: Settings) -> str | None:
    """None when the evidence is strong enough to answer, else why not (D21).

    With embeddings the raw similarity of the best chunk decides. Without them (no key, or fallback) the
    idf-weighted share of question terms found in the best chunk decides."""
    if not hits:
        return "nothing was retrieved"
    sims = [h.similarity for h in hits if h.similarity is not None]
    if sims:
        best = max(sims)
        if best < settings.refuse_similarity:
            return f"best similarity {best:.2f} is below {settings.refuse_similarity}"
        return None
    best = max(keyword_coverage(store, question, " ".join(h.heading_path) + " " + h.text) for h in hits)
    if best < settings.refuse_keyword_coverage:
        return f"best keyword coverage {best:.2f} is below {settings.refuse_keyword_coverage}"
    return None


def build_messages(question: str, sources: list[RetrievedChunk], heading_levels: int = 0) -> list[dict]:
    blocks = []
    for n, h in enumerate(sources, 1):
        pages = f"page {h.page_start}" if h.page_start == h.page_end else f"pages {h.page_start}-{h.page_end}"
        where = " > ".join(nearest(h.heading_path, heading_levels))
        blocks.append(f"[{n}] {h.file}, {pages}" + (f", section: {where}" if where else "") + f"\n{h.text}")
    user = "Sources:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


_CITE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def cited_numbers(text: str) -> list[int]:
    """Source numbers in the order first cited. `[1, 2]` counts as 1 and 2."""
    seen: list[int] = []
    for group in _CITE.findall(text):
        for part in re.split(r"[,;]", group):
            n = int(part)
            if n not in seen:
                seen.append(n)
    return seen


def clean_answer(text: str, count: int) -> tuple[str, list[int], list[int]]:
    """Remove citation numbers that were never given as sources. Returns the text, the valid numbers and the dropped ones."""
    numbers = cited_numbers(text)
    bad = [n for n in numbers if not 1 <= n <= count]

    def fix(m: re.Match) -> str:
        keep = [int(p) for p in re.split(r"[,;]", m.group(1)) if 1 <= int(p) <= count]
        return "".join(f"[{n}]" for n in keep)

    return _CITE.sub(fix, text).strip(), [n for n in numbers if n not in bad], bad


def neighbors(store: Store, hits: list[RetrievedChunk], settings: Settings) -> list[RetrievedChunk]:
    """The passages just before and after each top result, from the same file, that search did not return (D52)."""
    have = {(h.file, h.chunk_index) for h in hits}
    wanted = [(h.file, h.chunk_index + step) for h in hits[: settings.neighbor_sources]
              if h.chunk_index is not None for step in (-1, 1)]
    found = {(c.file, c.chunk_index): c for c in store.chunks if (c.file, c.chunk_index) in set(wanted) - have}
    return [RetrievedChunk(file=c.file, page_start=c.page_start, page_end=c.page_end, heading_path=c.heading_path,
                           text=c.text, ocr=c.ocr, ingested_at=c.ingested_at or None, chunk_index=c.chunk_index,
                           neighbor=True)
            for c in (found.pop(key, None) for key in wanted) if c is not None]


def source_list(hits: list[RetrievedChunk], settings: Settings) -> list[RetrievedChunk]:
    """What the model is given: the top results, then the neighbours appended to `hits`."""
    found = [h for h in hits if not h.neighbor]
    return found[: settings.answer_sources] + [h for h in hits if h.neighbor]


def refusal(hits: list[RetrievedChunk], notes: list[str], why: str, usage: Usage | None = None) -> QueryResponse:
    return QueryResponse(answer=REFUSAL_TEXT, refused=True, refusal_reason="insufficient_evidence", retrieved=hits,
                         notes=notes + [why], usage=usage or Usage())


def answer(store: Store, question: str, hits: list[RetrievedChunk], notes: list[str], settings: Settings,
           client: Mistral) -> QueryResponse:
    """Refuse on weak evidence, otherwise ask the model and map its [n] marks to citations."""
    why = evidence_note(store, question, hits, settings)
    if why:
        return refusal(hits, notes, why)
    hits = hits + neighbors(store, hits, settings)
    sources = source_list(hits, settings)
    messages = build_messages(question, sources, settings.context_heading_levels)
    result = client.chat(settings.large_model, messages, temperature=0.0)
    usage = Usage(input_tokens=result.input_tokens, output_tokens=result.output_tokens)
    text = result.text.strip()
    if NO_ANSWER in text:
        return refusal(hits, notes, "the model found no answer in the sources", usage)
    text, valid, dropped = clean_answer(text, len(sources))
    notes = list(notes)
    if dropped:
        notes.append(f"dropped citations to sources that were not provided: {dropped}")
    if not valid:
        return refusal(hits, notes, "the model answered without citing a source, so the answer was withheld", usage)
    citations: list[Citation] = []
    for n in valid:
        h = sources[n - 1]
        if any(c.file == h.file and c.page_start == h.page_start and c.page_end == h.page_end for c in citations):
            continue
        citations.append(Citation(file=h.file, page=h.page_start, page_start=h.page_start, page_end=h.page_end,
                                 ingested_at=h.ingested_at, ocr=h.ocr))
    return QueryResponse(answer=text, citations=citations, retrieved=hits, usage=usage, notes=notes)

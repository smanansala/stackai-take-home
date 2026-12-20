"""Stage 2: split an extracted document into chunks (D11 to D15).

Sections run from one heading to the next and are packed on their own, so a chunk never
crosses a heading. Tables are their own chunks. Token counts are estimated from characters.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from datetime import date

from .extraction import Document, Item
from .settings import Settings

ABBREVIATIONS = {
    "no", "nos", "sec", "fig", "art", "vs", "etc", "eg", "ie", "approx", "inc", "co", "ltd",
    "st", "dr", "mr", "ms", "mrs", "dept", "ref", "vol", "min", "max",
}
SENTENCE_END = re.compile(r"[.!?][\"\u201d')\]]*\s+(?=[\"\u201c(\[]?[A-Z0-9#$])")
CAPTION_MAX_TOKENS = 40


@dataclass
class Chunk:
    file: str
    chunk_index: int
    text: str
    context: str
    page_start: int
    page_end: int
    heading_path: list[str]
    kind: str  # "text" or "table"
    ocr: bool = False
    ingested_at: str = ""

    @property
    def id(self) -> str:
        return f"{self.file}#{self.chunk_index}"

    @property
    def embed_text(self) -> str:
        """What both indexes see: the context prefix, then the chunk text (D13)."""
        return f"{self.context}\n{self.text}"


# --------------------------------------------------------------------- helpers


def estimate_tokens(text: str, settings: Settings) -> int:
    return math.ceil(len(text) / settings.chars_per_token)


def split_sentences(text: str) -> list[str]:
    """Split at sentence ends, but not after abbreviations or a lone list marker like '1.'."""
    sentences, start = [], 0
    for match in SENTENCE_END.finditer(text):
        candidate = text[start : match.start() + 1]
        words = candidate.split()
        if len(words) < 2 or words[-1].rstrip(".").lower() in ABBREVIATIONS:
            continue
        sentences.append(candidate.strip())
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def hard_split(text: str, max_tokens: int, settings: Settings) -> list[str]:
    """Last resort for a sentence over the cap: split at word boundaries."""
    pieces, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and estimate_tokens(trial, settings) > max_tokens:
            pieces.append(current)
            current = word
        else:
            current = trial
    return pieces + [current] if current else pieces


# ----------------------------------------------------------------------- atoms


@dataclass
class Atom:
    """A paragraph, or one sentence of a paragraph that was too long, with its pages."""

    text: str
    page_start: int
    page_end: int
    new_paragraph: bool
    overlap: bool = False


def paragraph_atoms(item: Item, settings: Settings) -> list[Atom]:
    if estimate_tokens(item.text, settings) <= settings.chunk_cap_tokens:
        return [Atom(item.text, item.page, item.page_end, True)]
    atoms, first = [], True
    for sentence in split_sentences(item.text):
        for piece in hard_split(sentence, settings.chunk_cap_tokens, settings):
            atoms.append(Atom(piece, item.page, item.page_end, first))
            first = False
    return atoms


def tail_sentences(atoms: list[Atom], settings: Settings) -> list[Atom]:
    """The last whole sentences of a closed chunk, up to the overlap size."""
    picked: list[Atom] = []
    used = 0
    for atom in reversed([a for a in atoms if not a.overlap]):
        for sentence in reversed(split_sentences(atom.text)):
            cost = estimate_tokens(sentence, settings)
            if used + cost > settings.chunk_overlap_tokens:
                return picked
            picked.insert(0, Atom(sentence, atom.page_start, atom.page_end, False, overlap=True))
            used += cost
    return picked


def render_atoms(atoms: list[Atom]) -> str:
    out = ""
    for i, atom in enumerate(atoms):
        out += atom.text if i == 0 else ("\n" if atom.new_paragraph else " ") + atom.text
    return out


def pack_atoms(atoms: list[Atom], settings: Settings) -> list[list[Atom]]:
    """Group atoms into chunks of about the target size, starting each new chunk with overlap."""
    groups: list[list[Atom]] = []
    current: list[Atom] = []
    size = 0
    for atom in atoms:
        cost = estimate_tokens(atom.text, settings)
        has_new = any(not a.overlap for a in current)
        if has_new and size + cost > settings.chunk_target_tokens:
            groups.append(current)
            seed = tail_sentences(current, settings)
            seed_cost = sum(estimate_tokens(a.text, settings) for a in seed)
            current, size = (seed, seed_cost) if seed_cost + cost <= settings.chunk_cap_tokens else ([], 0)
        current.append(atom)
        size += cost
    if any(not a.overlap for a in current):
        groups.append(current)
    return groups


# ---------------------------------------------------------------------- tables


def row_text(row: list[str]) -> str:
    return " | ".join(row)


def table_groups(rows: list[list[str]], settings: Settings) -> list[list[list[str]]]:
    """Split a table into row groups under the cap. Each group starts with the header row."""
    header, body = rows[0], rows[1:]
    groups: list[list[list[str]]] = []
    current = [header]
    for row in body:
        trial = "\n".join(row_text(r) for r in current + [row])
        if len(current) > 1 and estimate_tokens(trial, settings) > settings.chunk_cap_tokens:
            groups.append(current)
            current = [header]
        current.append(row)
    groups.append(current)
    return groups


# -------------------------------------------------------------------- sections


@dataclass
class Section:
    path: list[str]
    blocks: list[Item] = field(default_factory=list)  # paragraphs and tables, in order


def sections_of(doc: Document) -> list[Section]:
    sections = [Section([])]
    stack: list[tuple[int, str]] = []
    for item in doc.items:
        if item.kind == "heading":
            while stack and stack[-1][0] >= item.level:
                stack.pop()
            stack.append((item.level, item.text))
            sections.append(Section([text for _, text in stack]))
        else:
            sections[-1].blocks.append(item)
    return [s for s in sections if s.blocks]


def nearest(path: list[str], levels: int) -> list[str]:
    """The `levels` headings closest to the text, or all of them for 0 (D52)."""
    return path[-levels:] if levels else path


def context_prefix(title: str, path: list[str], levels: int = 0) -> str:
    return " > ".join([title] + nearest([h for h in path if h != title], levels))


# "Edition 01/2023", "Rev. 2024-03-01", "Effective: 3/1/2024": the usual ways a document states which version it is
VERSION_STAMP = re.compile(
    r"\b(?:edition|revision|rev\.|version|effective)\s*:?\s*(?:\d{4}-\d{2}(?:-\d{2})?|(?:\d{1,2}/){1,2}\d{4})", re.I)


def document_info(doc: Document) -> str:
    """What tells this document apart from a near copy of it: the words of its file name and the version or date
    stated on page 1 (D13). Editions often share every heading and sentence but one."""
    words = " ".join(w for w in re.split(r"[\W_]+", doc.name.rsplit(".", 1)[0]) if w)
    stamp = VERSION_STAMP.search(" ".join(i.text for i in doc.items if i.page == 1))
    return " | ".join(part for part in (words, stamp.group(0) if stamp else "") if part)


def is_caption(item: Item | None, settings: Settings) -> bool:
    return (
        item is not None
        and item.kind == "paragraph"
        and item.text.lower().startswith("table")
        and estimate_tokens(item.text, settings) <= CAPTION_MAX_TOKENS
    )


# ------------------------------------------------------------------ the chunker


def merge_small_chunks(chunks: list[Chunk], settings: Settings) -> list[Chunk]:
    """Merge a text chunk under `chunk_min_tokens` into a neighbour in the same section (D29): the previous chunk,
    else the next one. The page range widens to cover both. A chunk never crosses a
    heading (D11), so a tiny chunk that is alone in its section stays."""
    out: list[Chunk] = []
    carry: Chunk | None = None  # a tiny chunk waiting to join the next chunk
    for c in chunks:
        if carry is not None and not (
            c.kind == "text" and carry.heading_path == c.heading_path
        ):
            out.append(carry)
            carry = None
        if carry is not None:
            c = replace(c, text=carry.text + "\n" + c.text, page_start=min(c.page_start, carry.page_start),
                        ocr=c.ocr or carry.ocr)
            carry = None
        if c.kind == "text" and estimate_tokens(c.text, settings) < settings.chunk_min_tokens:
            prev = out[-1] if out else None
            if prev is not None and prev.kind == "text" and prev.heading_path == c.heading_path:
                out[-1] = replace(prev, text=prev.text + "\n" + c.text, page_end=max(prev.page_end, c.page_end),
                                  ocr=prev.ocr or c.ocr)
            else:
                carry = c
            continue
        out.append(c)
    if carry is not None:
        out.append(carry)  # nothing follows: keep it rather than lose it
    return [replace(c, chunk_index=i) for i, c in enumerate(out)]


def chunk_document(doc: Document, settings: Settings, ingested_at: str | None = None) -> list[Chunk]:
    stamp = ingested_at or date.today().isoformat()
    ocr_pages = {p.number for p in doc.pages if p.ocr}
    chunks: list[Chunk] = []

    info = document_info(doc) if settings.context_document_info else ""

    def add(text: str, kind: str, section: Section, p0: int, p1: int, name: str = "") -> None:
        path = section.path + [name] if name else section.path
        chunks.append(
            Chunk(
                file=doc.name,
                chunk_index=len(chunks),
                text=text,
                context=" | ".join(p for p in (context_prefix(doc.title, path, settings.context_heading_levels), info) if p),
                page_start=p0,
                page_end=p1,
                heading_path=path,
                kind=kind,
                ocr=bool(ocr_pages & set(range(p0, p1 + 1))),
                ingested_at=stamp,
            )
        )

    for section in sections_of(doc):
        blocks = section.blocks
        run: list[Item] = []
        consumed: set[int] = set()  # indexes of captions already attached to a table

        def flush_run() -> None:
            atoms = [a for item in run for a in paragraph_atoms(item, settings)]
            for group in pack_atoms(atoms, settings):
                own = [a for a in group if not a.overlap]
                add(render_atoms(group), "text", section, min(a.page_start for a in own), max(a.page_end for a in own))
            run.clear()

        for i, item in enumerate(blocks):
            if i in consumed:
                continue
            if item.kind != "table":
                run.append(item)
                continue
            caption = None
            if is_caption(run[-1] if run else None, settings):
                caption = run.pop()
            elif is_caption(blocks[i + 1] if i + 1 < len(blocks) else None, settings):
                caption = blocks[i + 1]
                consumed.add(i + 1)
            flush_run()
            for rows in table_groups(item.rows, settings):
                text = "\n".join(row_text(r) for r in rows)
                if caption:
                    text = f"{caption.text}\n{text}"
                add(text, "table", section, item.page, item.page_end, item.name)
        flush_run()
    return merge_small_chunks(chunks, settings)

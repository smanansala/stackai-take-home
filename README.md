# Document Q&A: a RAG backend over PDFs

A small FastAPI backend that answers questions over PDFs you load through an API. Every answer cites the file and page it came from, and the system says "insufficient evidence" instead of guessing when the documents do not support an answer.

> **Status: complete prototype; runs end to end with Mistral, quality not yet measured.** The pipeline in [docs/spec.md](docs/spec.md) is built and tested (288 tests), except a model rerank, answer templates by intent and full audit logging: PDF reading, chunking and OCR; BM25 and embedding search with rank fusion; answers with citations; refusals; intent check, query rewrite and policy refusals; an evidence check; a chat page; request logging. **Run with the real Mistral models:** a six-question end-to-end check on two sample PDFs passed (2026-12-20): upload with OCR, embeddings, search, cited answers, a follow-up, both kinds of refusal and small talk. **Not measured yet:** answer quality on the full question sets, whether hybrid search beats keywords, how often the evidence check misses, and on real documents. The refusal thresholds are untuned guesses.

## Who this is built for

One assumption shapes the design: **the person asking is not technical and has not read the whole document.** They know their job and their problem, not the document's wording. These personas are assumptions made for this prototype; no users were interviewed.

| Persona | When they ask | How they might put it | What the document might say |
| --- | --- | --- | --- |
| Site manager or project engineer | On site, with a crew waiting | "How long do we keep the new floor damp?" | "maintained in a moist condition" |
| Claims adjuster or underwriter | Checking cover before acting | "A pipe froze in an empty flat, is that paid?" | "freezing ... while the dwelling is vacant" |
| Customer service staff | With a customer waiting | "Someone stole their things, what do they do now?" | "duties after loss ... theft" |

The example wordings are illustrations, not recorded questions.

| What is true of them | What the design does about it |
| --- | --- |
| Their wording cannot be predicted | Meaning-based search beside keyword search, merged so each one's best pick survives (below) |
| Some do quote a code or clause number | Keyword search keeps codes and numbers exact |
| They may not be able to spot a wrong answer | Every answer cites file and page, and unsupported questions are refused |
| They ask follow-up questions in passing | Follow-ups are rewritten into full questions before searching |
| They should not need the API | A plain chat page |

## Key decision: built for unpredictable questions

The people asking are not technical and have not read the whole document, so their wording cannot be predicted. Search therefore does not depend on them using the document's terms: meaning-based search covers their own words, keyword search covers codes and clause numbers when they do type them, and the two are merged so that each one's best pick survives (`rrf_k` = 10, not the usual 60).

On 13 questions about the synthetic sample documents, reworded in everyday language, the right passage reached the top 8 for 11 (9 at k=60, 6 by keywords alone). Meaning-based search alone reached 12, but found only 34 of 72 bare ID lookups. The sets are small and were written by the builder; see D17 in [docs/decisions.md](docs/decisions.md).

## What it does

- **Ingest:** upload one or more PDFs. The service extracts text page by page, splits it into chunks, embeds them and saves an index to disk.
- **Query:** ask a question in natural language. The service decides whether to search at all, rewrites the question, runs a hybrid keyword and semantic search, ranks the results and asks a language model to answer from the retrieved text only.
- **Cite:** each answer lists its sources as file, page and ingestion date.

The system is domain-agnostic: it contains no industry-specific logic. Anything that varies by document set is a setting.

## The problem and why it matters

Organizations keep their rules, specifications and procedures in PDFs. The answer to a day-to-day question is usually in there somewhere, but finding it means skimming long documents or asking a colleague, and a wrong or outdated answer can be costly. A document Q&A system is useful only if people can trust it, which is why this design puts accuracy and citations ahead of speed and treats "I don't know" as an acceptable answer.

Two evaluation scenarios show the same system under different pressures:

**A. Construction project assistant.** Site managers and project engineers need answers from specs, safety manuals, subcontracts and RFIs.

Problems
- Slow to search: answers are buried in thousands of pages.
- Inconsistent answers: people rely on memory or read different documents.
- Time pressure: crews wait while someone looks.

Impact
- Idle crews and schedule delays.
- A wrong clause means rework or a safety incident.
- A fast, cited answer removes the wait and the guesswork.

**B. Insurance claims and policy assistant.** Claims adjusters, underwriters and customer service staff need answers from policy forms by product, state and year, endorsements and riders, claims handling guidelines and regulatory bulletins.

Problems
- Slow to search: coverage is spread across policy forms, state variants and endorsements.
- Inconsistent answers: staff read different versions or ask different specialists.
- Time pressure: customers are waiting on their claims.

Impact
- A wrong coverage answer means a wrongful denial or an overpayment.
- Slow answers delay payment to customers.
- A cited answer speeds up routine checks, so specialists can focus on hard cases.

Scenario B is the stricter case: accuracy comes first and a slower, cited answer is acceptable because an adjuster reviews before acting. Both run on the same code, currently with the same default settings.

## Constraints from the brief

- FastAPI for the API and the Mistral AI API for embeddings and generation.
- No external library for search or RAG. BM25, cosine similarity and rank fusion are written in this repo with NumPy.
- No third-party vector database (bonus). The index is NumPy arrays and JSON on disk.
- Designed for a cap of under 1,000 PDFs.

## How it works

```mermaid
flowchart TD
    subgraph Ingestion
        A[PDF upload] --> B[Extract text per page]
        B --> C[Structure-aware chunking]
        B -- no text layer --> O[OCR with Tesseract]
        O --> C
        C --> D[Embed chunks with Mistral]
        C --> E[Build BM25 index]
        D --> F[(Index on disk)]
        E --> F
    end
    subgraph Query
        Q[User question] --> I{Intent check}
        I -- chit-chat --> R1[Friendly reply, no search]
        I -- knowledge question --> W[Rewrite question]
        W --> S1[BM25 search]
        W --> S2[Embedding search]
        F --> S1
        F --> S2
        S1 --> M[Reciprocal rank fusion]
        S2 --> M
        M --> K[Drop exact repeats, keep the top 8]
        K --> T{Above similarity threshold?}
        T -- no --> R2[Insufficient evidence]
        T -- yes --> G[Generate answer with citations]
        G --> V[Evidence check]
        V --> O[Answer, citations, sources]
    end
```

Every box above is built and has run with the real models in the six-question check (`tools/e2e_check.py`). How well each one does its job has not been measured.

## Design considerations

Each stage has one decision, the alternatives we rejected and the cost we accept.

### Chunking strategy

Structure-aware chunking with a size cap and a small overlap, falling back to a sentence window when a PDF has no usable structure.

1. **Extract per page** with PyMuPDF (free and open source under AGPL), keeping text blocks and font sizes. Lines that repeat on most pages (headers, footers, page numbers) are removed.
2. **Split on structure first.** Headings are detected from font size or weight; the text is split on headings and paragraphs and never crosses a heading boundary.
3. **Pack paragraphs to a target size** of about 500 tokens with a hard cap near 600. A paragraph over the cap is split at sentence boundaries, never mid-sentence.
4. **Overlap 10 to 15 percent** (about 50 to 75 tokens), carried over as whole sentences.
5. **Keep tables whole.** Each table is its own chunk, written as text with its header row repeated. A long table splits into row groups, each repeating the header.
6. **Prefix every chunk with context:** file title, heading path, the words of the file name and the version or date stated on page 1. The embedding and the BM25 index both use the prefixed text.
7. **Fall back gracefully.** With no detectable headings, a sliding window over sentences is used at the same size and overlap. Pages with no extractable text go to OCR (see below) and are then chunked like any other page.
8. **Store metadata** on every chunk: file, start page, end page, heading path, chunk index and ingestion date.

Target size, cap and overlap are settings. The default of 500 is a starting point: comparing 250, 500 and 800 tokens is *(planned)*. Because a chunk never crosses a heading, documents with frequent headings produce chunks far smaller than the target.

| Consideration | Why it matters | Cost we accept |
| --- | --- | --- |
| Chunk size | Small chunks retrieve precisely but lose context; large chunks dilute the embedding | About 500 tokens is a starting point, not yet tuned |
| Overlap | Protects answers that straddle a boundary | About 10 to 15 percent more chunks |
| Tables | A value without its column name is misleading | Repeated headers add tokens; table detection can miss on messy PDFs |
| Context prefix | Short chunks make no sense alone | Slightly higher embedding cost |
| Heading detection by font | Works on most structured documents | A heuristic; the sentence-window fallback covers the misses |

### OCR for pages with no text

Pages with no extractable text are read with OCR. So are small pictures of numbers beside the text, which some PDFs use for clause numbers. Real text stays the first choice because it is exact.

1. **Detect:** a page with fewer than a set number of characters (default about 20) counts as having no text.
2. **Render and read:** PyMuPDF renders the page to an image at about 300 DPI and Tesseract (free, open source, run locally) reads it.
3. **Check confidence:** Tesseract reports a confidence per word. A page below a set average confidence (default about 60) is flagged as unreadable and not chunked.
4. **Mark the result:** chunks from OCR carry an `ocr` flag, and the citation shows it so the user knows to verify the page.
5. **Leave codes alone:** the text cleanup that fixes hyphenation never edits tokens containing digits.

The thresholds are settings. OCR can misread characters (an O for a 0, an l for a 1), which is why OCR text is marked, and it takes seconds per page, so scanned pages slow ingestion. A hosted OCR service would read tables better but costs per page, so it is the upgrade path, not the default.

### Decisions by stage

| Stage | Decision | Alternatives rejected | Cost accepted |
| --- | --- | --- | --- |
| Extraction | Per-page text with PyMuPDF; OCR with Tesseract on pages with no text | OCR every page; one text dump per file | OCR is slower and can misread characters, so OCR text is marked and checked |
| Intent detection | A small model labels the message as chit-chat or knowledge question; when unsure, search | Keyword rules; always search | One extra call per query; some misclassification |
| Query rewrite | A small model makes the question standalone from chat history and keeps codes and numbers verbatim | Embed the raw question; multi-query expansion | One extra call; expansion left for later |
| Retrieval | BM25 plus cosine similarity over embeddings, merged by reciprocal rank fusion with k=10 | Weighted score sum; embeddings only; keywords only | Rank fusion ignores score size |
| Rerank | Drop exact repeats within a file and keep the top 8 by fused rank; an LLM-based rerank is the upgrade *(planned)* | A cross-encoder (needs an extra model or library) | Weaker ordering until the upgrade |
| Refusal | Return "insufficient evidence" when the best chunks fall below a similarity threshold | Always answer; ask the model to judge itself | Some answerable questions are refused |
| Generation | Numbered sources in the prompt, answer only from them, cite each claim, temperature 0 | Free-form answers | Longer prompts |
| Evidence check | A second model pass lists claims the sources do not support; they are flagged, the answer is kept | Trust the first answer | Extra latency and cost; the check can itself err |
| Index | NumPy arrays and JSON on disk, brute-force search | A third-party vector database; an approximate index | Sized for under 1,000 PDFs |

**Why hybrid search.** Keyword search finds exact terms such as clause numbers, codes and part numbers. Embedding search finds paraphrases. Reciprocal rank fusion merges the two ranked lists without having to compare their incompatible scores. Users are assumed to be non-technical and to use their own words, so the fusion constant is set low (10): a passage one search ranks at the top is not easily outvoted by passages both rank in the middle.

**Scale.** Under 1,000 PDFs is roughly 80,000 chunks (estimated at 40 pages per file). Their embeddings take about 330 MB in memory, and brute-force search stays fast, so no approximate index is needed. Ingestion is batched with retries because embedding that many chunks through the API takes time and can hit rate limits. Beyond this size the first change would be an approximate nearest-neighbor index or a real vector database.

## Settings

Everything that varies by document set lives in a settings file, so one codebase serves different uses. The main settings are chunk size, cap and overlap; number of results passed on; refusal thresholds; and model names for each step.

Only one settings file ships, `settings/default.json`, and both evaluation scenarios run with it. Separate settings for each scenario are *(planned)*, for when the thresholds have been measured.

## API

| Endpoint | Purpose |
| --- | --- |
| `POST /ingest` | Upload one or more PDFs as multipart form data. Returns per-file status: pages, chunks, pages read by OCR and pages that could not be read. |
| `POST /query` | Body: the question, optional chat `history` and `retrieval_only`. Returns the answer, `refused` and `refusal_reason`, citations (file, page, ingestion date), retrieved chunks, intent, `unsupported_claims`, `notes`, token usage and latency. Without a `MISTRAL_API_KEY` only `retrieval_only` works (503 otherwise). |
| `GET /documents` | The ingested files with page and passage counts. |
| `GET /` | The chat page. |

Example:

```bash
curl -F "files=@policy.pdf" -F "files=@manual.pdf" http://localhost:8000/ingest

curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What does section 3.4 require?"}'
```

Interactive API docs are served by FastAPI at `/docs`.

## Running it

Needs **Python 3.10 or newer** (tested with 3.11) and, for scanned pages, the Tesseract program.

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                                   # 288 tests, under a minute, no API key needed
export MISTRAL_API_KEY="your-key"        # never commit the key
python -m tools.e2e_check                # run first: a few cheap calls through every step (six questions)
python -m tools.smoke_real               # checks model names, embeddings, JSON mode and a small end-to-end search
uvicorn app.main:app --reload            # then open http://localhost:8000
python -m tools.inspect_chunks eval/corpus/construction/rfi_log.pdf   # print the chunks of a PDF

# load a folder of PDFs from the command line
python -m tools.ingest_folder eval/corpus/insurance --url http://localhost:8000
curl -s localhost:8000/query -H 'content-type: application/json' \
  -d '{"question": "What is the wind and hail deductible?"}'
```

Without a key the service still starts: `/ingest` indexes for keyword search and says so in `warnings`, and `/query` works with `"retrieval_only": true`. With a key, `/ingest` also embeds each passage (cached by text, so re-uploads cost nothing).

`/ingest` takes multipart `files` and returns one status per file (pages, chunks, pages read by OCR, unreadable pages, a warning for a damaged file that had to be repaired, or an error for an empty, oversized, password-protected, non-PDF or unreadable file). A question is 1 to 2000 characters. Re-sending an unchanged file is skipped. The index is saved under `data/` and reloaded on start. Every ingest and query writes one JSON line to the `rag` logger.

Settings come from `settings/default.json`; point `RAG_SETTINGS` at another file to change them. The two refusal thresholds (`refuse_similarity`, `refuse_keyword_coverage`) are untuned guesses: tune them on the golden sets. OCR needs the Tesseract program: `brew install tesseract` (macOS) or `apt install tesseract-ocr` (Linux); without it, scanned pages are reported as unreadable and everything else still works.

The chat page is a single file served by the same app: upload panel with per-file status, and answers whose citations open the cited passage when clicked. When no answer can be generated, it shows the closest passages instead, labelled as search results.

## Evaluation

Quality is measured on fixed question sets over synthetic documents with planted facts, so the right answers are known: 15 questions for each of the two scenarios, 16 and 12 more over documents that copy harder real layouts, and 17 and 16 harder reworded, unanswerable, small-talk and policy questions. Each set has a tuning split and a held-back split. See [eval/HARNESS_README.md](eval/HARNESS_README.md) for how to run it.

Keyword-only retrieval, 2026-12-20 (questions where the right page was in the top 5):

| Set | Passed |
| --- | --- |
| construction, insurance | 12 of 12, 11 of 11 |
| construction_v2, insurance_v2 | 14 of 14, 10 of 10 |
| construction_hard, insurance_hard (reworded questions) | 3 of 6, 3 of 5 |

The first four sets were used while building, so they show the system works on what it was built against, not how it does on new documents. The misses on the reworded questions are what search by meaning is meant to fix; that has not been measured. A full run with real answers has not been done.

On a full run the harness reports retrieval hit rate, citation accuracy, correct and false refusals, and latency. Checking the unsupported-claim rate and trying a few unrelated public PDFs as a generality check are *(planned)*.

## Limits and next steps

- OCR is free and local (Tesseract), so it misreads more than a paid service, especially on tables and poor scans. OCR pages are marked in citations, and low-confidence pages are flagged and not searched.
- Tables rely on layout detection and can be missed on messy files.
- The evidence check is a language model and can miss errors; its miss rate has not been measured.
- Brute-force search is sized for under 1,000 PDFs.
- No per-user access control: all ingested documents are searchable by every user. There is no way to delete a document through the API.
- Heading detection is often wrong on real documents (list labels or fragments read as headings), which affects chunk size and section labels.
- Headings in a PDF without bookmarks are judged by type size and weight, which can go badly wrong on long documents (D51).
- Imperfect structure is tolerated, not solved: passage labels keep only the nearest headings. Sending neighbouring passages is built but off, because it costs about a quarter more input per question and is not yet shown to improve answers (D52).
- Keyword stemming is a few English endings; irregular forms ("paid", "pay") do not match.
- Keyword search only handles the letters a to z and digits: accented words are split and scripts such as Chinese are not searchable by keyword.
- A page with both text and a scanned image is not OCR'd, so the text in the image is missed.
- The log records the question and counts, not the answer or its sources.

## Libraries and services

- [FastAPI](https://fastapi.tiangolo.com/) and [Uvicorn](https://www.uvicorn.org/): API server
- [PyMuPDF](https://pymupdf.readthedocs.io/): PDF text and layout extraction (AGPL)
- [NumPy](https://numpy.org/): vectors, similarity search and BM25 arithmetic
- [Mistral AI API](https://docs.mistral.ai/): embeddings and language models
- [Tesseract](https://github.com/tesseract-ocr/tesseract) and [pytesseract](https://github.com/madmaze/pytesseract): free OCR for pages with no text
- [Pydantic](https://docs.pydantic.dev/): request and response models

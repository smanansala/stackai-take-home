# Decision log

A running record of product decisions: the use case, the scope, the stack and how the system is built. For each, what we chose, why, what we rejected and what it costs. Newest decisions go at the bottom of each section. Update this file in the same commit as the change it describes.

Working-process rules, such as build order, commit habits and where the docs live, are not logged here. They live in `CLAUDE.md`. Decision numbers are never reused or renumbered: D4 and D5 were process decisions and were removed, so the numbering skips them.

**Status values**
- **Required:** set by the take-home brief.
- **Decided:** chosen by the project owner.
- **Proposed:** recommended in planning, not yet confirmed or tested. Revisit after evaluation.
- **Open:** not decided. See the end of this file.
- **Confirmed:** a test or real use backed the decision. The entry has a "Tested" line with the result.

Dates are 2026-12-19 unless noted.

---

## How to change a decision

Testing and real use will change some of these decisions. Change the entry in place, so there is one entry per decision, and keep a short history line so the reasoning is never lost.

1. **Edit the entry** so it states the current decision, why, what was rejected and what it costs.
2. **Add a line to its History list** with the date, what the decision used to be, why it changed and the evidence (what was tested, on what data, the numbers, and the commit or test run). "It felt better" is not evidence.
3. **Move the old choice into "Rejected"** with its test result, so the reasoning for the competing option stays.
4. **Log confirmations too.** Add a "Tested" line with the result and date when a test backs a decision.
5. **Log failed experiments.** A rejected option with test numbers goes in "Rejected", so nobody repeats the experiment.
6. **Commit the log with the change.** The code, spec and log changes go together, and the commit message names the entry (for example "Reduce chunk size to 400 tokens (D11)").
7. **Update the README only when the new behaviour works** and has a test.

Numbers are never reused or renumbered.

### Entry template

```
### Dn. Short title
- **Status:** Proposed | Decided | Confirmed
- **Decision:** what we do now.
- **Why:** the reasoning.
- **Rejected:** alternatives, with test results where we have them.
- **Cost:** what we give up.
- **Tested:** result and date (added when a test confirms or contradicts this).
- **History:**
  - 2026-12-19: first version of this decision.
  - (date): changed from X to Y because Z. Evidence: what was tested, the numbers, the commit or run.
```

---

## Scope

### D1. A generic system, tested with two scenarios
- **Status:** Decided
- **Decision:** Build a general-purpose Q&A backend over any PDFs loaded through the API. Use two evaluation scenarios to justify tradeoffs and build the tests, and keep industry-specific logic out of the code.
- **Why:** The brief gives no use case, and reviewers will likely load their own files. A system tuned to one industry could look worse on their documents.
- **Rejected:** One fixed use case with domain-specific prompts and settings.
- **Cost:** Settings must be flexible, and a generality check is needed to prove nothing is tuned to a scenario.

### D2. Scenarios: construction and insurance claims
- **Status:** Decided
- **Decision:** Scenario A is a construction project assistant. Scenario B is an insurance claims and policy assistant.
- **Why:** Both put accuracy ahead of speed and both have large document sets. Insurance adds a harder case: endorsements override base policy forms, and forms differ by state and year. Its risk is real but sits in the middle of the strictness scale, because an adjuster reviews answers.
- **Rejected:** Bank compliance (too strict, a regulatory-grade setting). HR policy assistant (too small to justify a large corpus). Contract repository (needs every matching clause across files, which top-k retrieval does not do). Security questionnaire assistant (smaller corpus).
- **Cost:** Two test sets to build.

### D3. Corpus cap of under 1,000 PDFs
- **Status:** Decided
- **Decision:** Design for under 1,000 PDFs, roughly 80,000 chunks at an estimated 40 pages per file.
- **Why:** Gives a realistic enterprise-sized corpus. At this size, embeddings take about 330 MB in memory, and brute-force search stays fast.
- **Rejected:** "A few hundred" files (too small to be compelling).
- **Cost:** Ingestion must be batched, retried and resumable, because embedding about 80,000 chunks through the API takes time and can hit rate limits.

---

## Stack and constraints

### D6. FastAPI and the Mistral AI API
- **Status:** Required
- **Decision:** FastAPI for the API, Mistral for embeddings and all language-model steps.
- **Why:** The brief requires both.

### D7. No external library for search or RAG
- **Status:** Required
- **Decision:** BM25, cosine similarity and rank fusion are written in this repo with NumPy.
- **Why:** The brief forbids search and RAG libraries.
- **Interpretation:** A PDF parser and an OCR engine are not search or RAG, so they are allowed. Worth confirming with the recruiter in one line.

### D8. No third-party vector database
- **Status:** Proposed (a bonus in the brief)
- **Decision:** Store chunks and embeddings as NumPy arrays and JSON on disk, with brute-force search.
- **Why:** It meets the bonus and is simpler than adding a database. At about 80,000 chunks, brute force is fast enough.
- **Rejected:** A vector database. An approximate-nearest-neighbor index.
- **Cost:** Not built for millions of chunks. At that size the first change would be an approximate index or a real vector database.

### D9. PDF text extraction with PyMuPDF
- **Status:** Decided
- **Decision:** Use PyMuPDF to read text, text blocks and font sizes page by page.
- **Why:** Fast, free, and exposes font sizes for heading detection. It is dual-licensed: free and open source under AGPL, with a paid commercial license for closed-source use.
- **History:** Briefly switched to pdfplumber (MIT) over a cost concern, then reverted once it was clear that the open-source license is free.
- **Rejected:** pdfplumber (slower, but a simpler MIT license), pypdf (weak on layout), a hosted extraction API (cost and a dependency).
- **Cost:** AGPL means that distributing the code or running it as a network service requires offering the source under a compatible license. A public repo for the take-home meets that. It would matter if the project became closed-source and hosted.

### D10. OCR only on pages with no text, using Tesseract
- **Status:** Decided (the idea). Proposed (the engine and thresholds).
- **Decision:** A page with fewer than about 20 characters is rendered to an image at about 300 DPI and read with Tesseract. A page below an average confidence of about 60 is flagged as unreadable and not searched. OCR chunks carry an `ocr` flag, and citations show it.
- **Why:** Scanned pages would otherwise be invisible to search. Real text is exact, so OCR is only used where needed. Tesseract is free and local, which fits the free-tools preference and keeps documents on the machine.
- **Rejected:** OCR on every page (slower, and can misread codes). Skipping scanned pages entirely. A hosted OCR such as Mistral's (better on tables, but costs per page, so it is the upgrade path).
- **Cost:** OCR can misread characters (an O for a 0, an l for a 1), takes seconds per page, and Tesseract is a system program that needs its own install step. Text cleanup never edits tokens containing digits. Thresholds are guesses to tune on real scanned pages.

---

## Chunking

### D11. Structure-aware chunking with a size cap and overlap
- **Status:** Proposed
- **Decision:** Split on headings, then paragraphs. Pack paragraphs to about 500 tokens (cap near 600). Split oversized paragraphs at sentence ends. Overlap 10 to 15 percent in whole sentences. Fall back to a sentence window when no headings are found.
- **Why:** Keeps a clause or section together, so each chunk holds one complete idea. That improves matching and gives citations that point to meaningful passages.
- **Rejected:** Fixed-size windows (cut sentences and clauses in half).
- **Cost:** Depends on heading detection, which is a heuristic. The fallback covers misses. Size and overlap are starting points to test (250, 500 and 800 tokens).
- **Tested:** 2026-12-19, phase 2, structure only (no retrieval yet). On both synthetic corpora (45 PDFs, 214 chunks) no chunk passes the 600-token cap and every chunk has a valid page range. Median chunk is 44 tokens and the largest 482, because these documents have a heading every few clauses and chunks never cross a heading. The 250, 500 and 800 comparison will show little difference on this corpus until it has long sections; plan to add a few real PDFs with long sections before drawing a conclusion. Status stays Proposed until retrieval is measured.
- **History:**
  - 2026-12-19: first version of this decision.
  - 2026-12-19: implemented in `app/chunking.py`. Added: a chunk's page range covers its own text, not the overlap; a single sentence over the cap is split at word boundaries as a last resort. Evidence: `tests/test_chunking.py`.

### D12. Tables are kept whole, with the header repeated
- **Status:** Proposed
- **Decision:** Each table is its own chunk written as text. A long table splits into row groups, each repeating the header row.
- **Why:** A value without its column name is misleading, such as a deductible with no label.
- **Cost:** Repeated headers add tokens, and table detection can miss borderless tables.
- **Tested:** 2026-12-19, phase 2. All 7 table pages in the corpora are found by PyMuPDF's table finder and kept as single chunks with the header row and the caption. Borderless tables are not in the corpus, so that case is untested.

### D13. Chunks carry a context prefix
- **Status:** Proposed
- **Decision:** Prefix each chunk with the file title and heading path before embedding and keyword indexing.
- **Why:** Short chunks make no sense alone. The prefix tells the search what they belong to.
- **Cost:** Slightly higher embedding cost, and a possible bias toward title words. Test with and without it.

### D14. Pages are metadata, not split points
- **Status:** Proposed
- **Decision:** Chunks may cross page breaks. Each stores a start and end page, and citations show the range.
- **Why:** Splitting at page breaks would cut clauses and tables in half.
- **Tested:** 2026-12-19, phase 2. A paragraph that runs across a page break is joined when the first part has no closing punctuation and the next page starts in lowercase; the chunk then shows both pages. Overlap text from an earlier page does not widen a chunk's page range. Evidence: `tests/test_extraction.py`, `tests/test_chunking.py`.

### D15. Token counts are estimated at about 4 characters per token
- **Status:** Proposed
- **Decision:** Estimate instead of using a tokenizer library.
- **Why:** Avoids another dependency, and the size cap has enough headroom to absorb the error.
- **Cost:** Chunk sizes are approximate, and codes and numbers split into more tokens than the estimate suggests.

### D26. Reading a page: headers and footers, headings and paragraphs from layout
- **Status:** Proposed
- **Decision:** Work from what PyMuPDF reports per line (text, font size, bold, vertical position) and PyMuPDF's table finder. A margin line whose text, with digits replaced, repeats on at least half the pages (and at least two) is a header or footer and is dropped. A line at least 1.1 times the body font size is a heading; the level comes from ranking the distinct heading sizes. A short line that is entirely bold at body size is the lowest-level heading. A new paragraph starts when the gap between line tops is over 1.5 times the font size. All of these thresholds are settings.
- **Why:** Needs no model call, runs in about a second for 45 files, and works from layout alone, so nothing is specific to a document type (D1).
- **Rejected:** Matching numbered clause patterns such as "3.4.1" to find headings (ties the code to documents that number clauses). A model call per page to find structure (slow, costly, and adds nondeterminism at ingestion).
- **Cost:** A heuristic. It cannot tell a section heading from a numbered clause that is set in a larger font, and a one-page file keeps its footer because nothing repeats. Multi-column pages rely on the order PyMuPDF reports. Headings of one size are siblings, so "3.3 Hot Work" sits beside "3. Fall Protection" instead of under it. The sentence-window fallback in D11 covers files where no headings are found.
- **Tested:** 2026-12-19, phase 2. On the synthetic corpora the footer is removed from every page, heading levels and heading paths come out as expected on the files read by eye, and the pages found to have no text match the corpus manifest's scanned pages exactly. Real PDFs are messier and have not been tried; run a few before relying on this.
- **History:**
  - 2026-12-19: first version of this decision. Evidence: `app/extraction.py`, `tests/test_extraction.py`.

---

## Retrieval

### D16. Hybrid search: keyword plus embeddings
- **Status:** Proposed
- **Decision:** Run BM25 and embedding search on the rewritten query and merge the results.
- **Why:** Embeddings find paraphrases but blur exact codes and numbers. Keyword search finds exact terms such as form numbers, clause numbers and amounts. The brief also asks how the two are combined.
- **Rejected:** Embeddings only (misses exact terms). Keywords only (misses paraphrases).
- **Cost:** More code and a second index. To be justified by running the test set three ways: keywords only, embeddings only and hybrid.

### D17. Merge with reciprocal rank fusion, k=60
- **Status:** Proposed
- **Decision:** Score each chunk as 1/(60 + rank) in each list and add the scores.
- **Why:** BM25 and cosine scores are on different scales and cannot be compared directly. Rank fusion uses only ranks, needs no tuning data and rewards chunks that both searches like.
- **Rejected:** A weighted sum of normalized scores (needs normalization and a weight to tune). Interleaving results (ignores agreement).
- **Cost:** Ignores how strong a match is, counts both lists equally and can put the right chunks in the wrong order. For that reason the refusal threshold uses the raw embedding similarity, not the fused score. Compare against a weighted sum on the test set.

### D18. Rerank: deduplicate first, add a model rerank later
- **Status:** Proposed
- **Decision:** The first version removes duplicates and near-duplicates (such as an older version of the same text) and keeps the top 5 by fused rank. A language-model rerank is the planned upgrade.
- **Why:** A cross-encoder reranker needs an extra model or library. A simple step gets most of the value first.
- **Cost:** Weaker ordering until the upgrade.

### D19. Intent check and query rewrite use a small model
- **Status:** Proposed
- **Decision:** A small Mistral model labels each message as chit-chat or a knowledge question, and rewrites the question to stand alone using chat history while keeping codes and numbers unchanged. When unsure, search.
- **Why:** Greetings should not trigger a search, and follow-up questions like "and for level 4?" need context to be searched well.
- **Rejected:** Keyword rules for intent. Searching on the raw question.
- **Cost:** Two extra model calls per query, and some misclassification.

---

## Answering

### D20. Answers cite sources and use only the retrieved text
- **Status:** Proposed
- **Decision:** The prompt lists numbered sources, instructs the model to answer only from them and cite each claim, and runs at temperature 0.
- **Why:** Trust depends on being able to open the cited page and check.
- **Cost:** Longer prompts.

### D21. Refuse below a similarity threshold
- **Status:** Proposed (planned, not in the first version)
- **Decision:** If the best retrieved chunks fall below a set raw embedding similarity, skip generation and return "insufficient evidence".
- **Why:** Without it, the model may answer from general knowledge when the documents say nothing. The brief lists this as an extra feature.
- **Cost:** Some answerable questions are refused. A near-miss question with matching keywords can still pass, so an evidence check is the second layer. The value is a per-scenario setting tuned on the test set.

### D22. Evidence check on the answer
- **Status:** Proposed (planned)
- **Decision:** A second model pass checks each answer sentence against the sources and flags unsupported ones.
- **Why:** Catches claims the sources don't support.
- **Cost:** Extra latency and cost, and the check can itself be wrong. Report its measured miss rate instead of treating it as a guarantee.

---

## Settings and testing

### D23. Everything that varies by corpus is a setting
- **Status:** Proposed
- **Decision:** Chunk size, cap and overlap, results passed on, similarity threshold, model names for each step, OCR thresholds and the latency budget live in a settings file. The two scenarios are two settings presets on the same code.
- **Why:** Supports D1 and lets the same code serve different use cases.
- **History:**
  - 2026-12-19: first version of this decision.
  - 2026-12-19: implemented as a Pydantic model in `app/settings.py`, loaded from the file named in `RAG_SETTINGS` or from defaults. `settings/default.json` mirrors the defaults and a test keeps them equal. Only settings that existing code uses are defined; later phases add theirs.

### D24. Priority order: accuracy, then speed, then cost
- **Status:** Open (assumed)
- **Decision:** Accuracy and faithfulness first, latency second, cost third, in both scenarios.
- **Why:** In both scenarios a wrong answer costs far more than a few extra seconds.
- **Cost:** Slower answers and more model calls. See the open questions below.

### D25. Two golden question sets plus a generality check
- **Status:** Proposed
- **Decision:** About 25 questions per scenario against synthetic documents with planted facts, so the right answers are known. Then ingest 2 to 3 unrelated public PDFs with no changes to confirm nothing is tuned to either scenario.
- **Why:** The brief provides no documents. Planted facts give exact ground truth.
- **Cost:** Two test sets to build. Targets are proposals to agree on before building and then fix.

---

## Open questions

1. **Wrong answer or unnecessary refusal: which is worse?** Assumed "wrong answer is worse" for both scenarios. Insurance may deserve a looser answer because an adjuster reviews every result.
2. **Response-time target.** Assumed under 6 seconds with the evidence check always on. Not confirmed.
3. **Three-way response.** Answer, show "closest passages, not confirmed", or refuse. Raised in planning, not adopted.
4. **How we prove it works.** Two golden sets and a generality check are assumed, not confirmed.
5. **Table handling.** Tables are kept whole where detected. How far to go on borderless tables is undecided.
6. **Mistral model names.** Settings use the aliases `mistral-embed`, `mistral-small-latest` and `mistral-large-latest`. A web check on 2026-12-19 found `mistral-embed` listed as a current embedding model and the two `-latest` names in use, but the large-model name and its version were not confirmed from Mistral's own docs. Confirm against the models list for the API key in phase 4, before the first call.
7. **Parser question for the recruiter.** Confirm that a PDF parser and an OCR engine are allowed under "no external library for search or RAG".

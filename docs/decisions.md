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
- **Status:** Decided (the idea and the engine). Proposed (the thresholds).
- **Decision:** A page with fewer than about 20 characters is rendered to an image at about 300 DPI and read with Tesseract. A page below an average confidence of about 60 is flagged as unreadable and not searched. OCR chunks carry an `ocr` flag, and citations show it.
- **Why:** Scanned pages would otherwise be invisible to search. Real text is exact, so OCR is only used where needed. Tesseract is free and local, which fits the free-tools preference and keeps documents on the machine.
- **Rejected:** OCR on every page (slower, and can misread codes). Skipping scanned pages entirely. A hosted OCR such as Mistral's (better on tables, but costs per page, so it is the upgrade path).
- **Cost:** OCR can misread characters (an O for a 0, an l for a 1), takes seconds per page, and Tesseract is a system program that needs its own install step. Text cleanup never edits tokens containing digits. Thresholds are guesses to tune on real scanned pages.
- **Tested (2026-12-20):** I ran into pages we could not parse. On a Mac without Tesseract, the scanned pages had no text to extract, so they were reported as unreadable: harness validation found 4 problems and 4 scanned-page questions failed (keyword search passed 42 of 47). With Tesseract 5.5.6 installed, the same code and questions validated cleanly and passed 46 of 47; the one remaining failure (I01) is not a scanned page. All on the synthetic corpora, so accuracy on real scans is still untested.
- **History:**
  - 2026-12-20: the engine was Proposed; now Decided because of the result above.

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
- **Status:** Decided
- **Decision:** Before embedding and keyword indexing, each chunk is prefixed with the document title, its heading path, the words of the file name and the version or date stated on page 1 ("Edition 01/2023", "Rev. 2024-03-01", "Effective 3/1/2024"). `context_document_info` turns the last two off.
- **Why:** Short chunks make no sense alone. Two editions of a form can share every heading and sentence but one, so without the edition in the chunk a search cannot tell them apart.
- **Rejected:** Title and heading path only (failed I01). File name only: I01 still failed, insurance hit@1 55% to 64%. Version line only: I01 passed, insurance hit@1 stayed 55%. Raising the number of results instead: the right page was ranked 9th, and it would not fix the ordering.
- **Cost:** Slightly higher embedding cost, and a possible bias toward title and file-name words. A file name with no meaning adds noise. Files already indexed keep their old context until they are removed from the index and ingested again.
- **Tested (2026-12-20):** keyword retrieval on the four sets: 46 of 47 to 47 of 47; insurance hit@1 55% to 73%, hit@3 91% to 100%, MRR 0.76 to 0.89; the other three sets unchanged. This change was chosen after seeing I01, on synthetic documents, so treat it as fitted to them until it is checked on other documents. Not tested with real embeddings.
- **History:**
  - 2026-12-19: title and heading path.
  - 2026-12-20: added file-name words and the stated version, for the reasons and numbers above.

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
  - 2026-12-20: phase 2b refined it with D27 to D32 (columns, decoration lines, tiny chunks, per-page body size, sentences, alternating footers) after the generated v2 corpora, which copy real document layouts, exposed the failures. Running headers of one section are handled by D43. Short chunks on the real safety booklet (80 of 291 under 30 tokens) were read on 2026-12-20: most are complete short answers or directory entries alone under their own heading, so merging them would cross headings (D11) and no change was made. Still not confirmed on real files: list labels and single-word justified runs split into their own lines (seen in a real policy form, not reproduced).

### D27. Read multi-column pages column by column
- **Status:** Accepted
- **Decision:** Split a text line into segments where the gap between two spans is wider than `column_gap_ems` times the font size. On a page where the segments fall into two or more vertical bands separated by a gutter (at least `column_min_gutter` points wide, crossed by at most 2 percent of the segments), read each band top to bottom, left to right. A band counts only if it is at least 15 percent of the page wide, holds at least four segments and averages at least `column_min_words` words a segment. Lines that span the page width (titles, banners) split the page into stretches, and each stretch is read the same way.
- **Why:** Real documents, such as a three-column rule appendix, write their text row by row, so PyMuPDF reports one "line" holding a row from every column and the chunks mix three entries (test `test_three_column_entry_is_read_down_the_column`).
- **Rejected:** Trusting the order the PDF stores (it is row by row in exactly the files that need this). A layout model (slow, a new dependency).
- **Cost:** A heuristic. The words-per-segment test keeps borderless tables with short cells and label columns from being read as columns, but a table whose cells hold full sentences would be read down its columns. A column whose text overlaps its neighbour by more than 2 percent of the lines is not split. Tables PyMuPDF finds are still read as tables.
- **Tested:** 2026-12-20. The generated rule text writes its glossary row by row, as the real rule document does; its entries (Type IB, 250 pounds) now come out whole. Unit tests: two columns written row by row, a borderless table of short cells, a label column beside running text, and a full-width line between two stretches of columns. With column reading switched off the first and last of these fail. The 3-column file in the real set was not re-checked yet.
- **History:**
  - 2026-12-20: proposed. Evidence: `tests/test_corpus_v2.py` (rule text, appendix A).
  - 2026-12-20: built (`column_order`, settings `column_gap_ems`, `column_min_gutter`, `column_min_words`) and accepted on the generated corpora. The first version required a completely empty gutter and failed on the generated file because PyMuPDF reports base-14 font text slightly wider than it is drawn; the 2 percent tolerance fixed that.

### D28. Drop decoration lines
- **Status:** Accepted
- **Decision:** A line with no letters or digits (rows of asterisks, rules made of dashes or underscores) is dropped.
- **Why:** Guide specifications frame notes with rows of asterisks; the framing became a heading and every note was filed under it (test `test_asterisk_banner_is_not_a_heading`).
- **Cost:** A legitimate line made only of symbols (a lone "***" scene break) is lost; nothing in the target documents depends on one.
- **Tested:** 2026-12-20. The guide specification's banners no longer reach any heading path. The NOTE text inside a banner is a full sentence in bold, so D31 keeps it as body text; no separate rule for long bold runs was needed.
- **History:**
  - 2026-12-20: proposed. Evidence: `tests/test_corpus_v2.py` (guide specification).
  - 2026-12-20: built in `read_lines` and accepted on the generated corpora.

### D29. Merge very small chunks into a neighbour
- **Status:** Accepted
- **Decision:** A text chunk under `chunk_min_tokens` is merged into the previous text chunk of the same section, or if there is none into the next text chunk of the same section, and the page range widens to cover both. A chunk never crosses a heading (D11), so a tiny chunk that is alone in its section is kept.
- **Why:** A one-line cover fragment such as an edition date became a chunk of its own; such chunks retrieve badly and cost an embedding call each (test `test_no_chunk_is_just_a_fragment`).
- **Cost:** A tiny fact next to an unrelated one shares a chunk; the chunk's context prefix comes from the larger neighbour.
- **Tested:** 2026-12-20. Unit tests: a fragment joins the previous chunk and the indexes stay in order; a fragment alone in its section (an edition date on a cover) is kept. On the generated corpora no chunk under 40 characters sits next to a chunk of its own section. Reading a real file, the list-label fragments that motivated this were not reproduced by the generated files, so the fix is checked against the rule, not against that file.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built (`merge_small_chunks`, setting `chunk_min_tokens`) and accepted on the generated corpora.

### D30. Body size is found per page
- **Status:** Accepted
- **Decision:** The body font size is the most common size, by characters, on each page that has at least `body_size_min_chars` of text. Shorter pages (covers, dividers) use the size for the whole file. Heading sizes and levels still come from the whole file.
- **Why:** In a rule document whose long appendix is set in 8 pt, the 10.5 pt body text was taken as headings, and a whole page of the rule dropped out of the chunks (test `test_run_in_paragraph_label_stays_with_its_paragraph`). Forms with a page set in large type fail the same way. D31 hides this on the generated rule text, because those paragraphs end in a full stop; the unit test `test_body_text_on_a_page_of_larger_type_is_not_read_as_headings` uses a paragraph that does not.
- **Cost:** A page of all headings (a long contents list in large type) reads as body.
- **Tested:** 2026-12-20. The unit test fails with a file-wide body size and passes with the per-page size; a short cover page still has its title read as a heading. The generated rule text now chunks its page 2.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built (`page_body_size`, setting `body_size_min_chars`) and accepted on the generated corpora.

### D31. A complete sentence is not a heading
- **Status:** Accepted
- **Decision:** A line that would be a heading by size or bold, but ends with a full stop and has at least `heading_sentence_min_words` words, is body text.
- **Why:** Policy forms set a key sentence in large bold type in the middle of a column ("You must send us a signed proof of loss within 60 days after we ask for it."). As a heading it left the chunk text (test `test_form_proof_of_loss_sentence_is_whole_and_on_the_right_pdf_page`).
- **Cost:** A long numbered heading that ends with a full stop is read as body. Sentences are found by joining consecutive lines of one size and weight, so a sentence that wraps counts once.
- **Tested:** 2026-12-20. The 01/2023 and 01/2025 forms now keep the proof-of-loss sentence in the chunk text, on the right PDF page, and the large-type page is body text again. With the setting turned off the sentence becomes a heading, so the test does fail without the fix.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built (`mark_sentences`, setting `heading_sentence_min_words`) and accepted on the generated corpora.

### D32. Recognise footers that alternate between odd and even pages
- **Status:** Accepted
- **Decision:** In addition to D26's half-of-pages rule, a margin line is a header or footer when it appears on at least two pages and on nearly all pages of one parity (odd or even) among the pages that have text.
- **Why:** A running footer that alternates by page covers half the pages, and a cover page with no text pushes it just under the half rule (test `test_footers_do_not_leak_into_chunks`).
- **Cost:** A margin line that happens to repeat on every other page is dropped.
- **Tested:** 2026-12-20. Unit tests: even and odd footers over six pages with a text-less cover are both removed; a margin line on two of six pages is kept. The commentary's two footers no longer reach any chunk. With the parity rule switched off both of these tests fail.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built in `repeated_keys` (the 90 percent figure is fixed in code, not a setting) and accepted on the generated corpora.

### D33. Tokenizer keeps codes whole and adds their parts
- **Status:** Accepted
- **Decision:** Lowercase; a term is letters and digits with optional inner `-`, `.`, `/` or `,`, kept whole, plus the parts of any term that has separators. Commas inside numbers and a leading `$` are dropped. Words of letters only, longer than three, are reduced to a rough stem (plural, "-ing", "-ed", doubled final consonant, final "e"). Anything with a digit stays exact. No stop words. The index records the tokenizer version and is rebuilt when it differs.
- **Why:** The questions turn on exact strings: form numbers, standard designations, amounts. Keeping the whole term matches them exactly, and the parts still let a query for `C143` find `HPS-C143`. Nothing here depends on a document type (D1).
- **Rejected:** Splitting on every punctuation mark (loses exact codes and makes `2,500` match `2` and `500`). No stemming (the first version; it cost a real answer, see History). A stemming library (the rules are short, and a library invites the question of whether it counts as a search library).
- **Cost:** English endings only. Some unrelated words will share a stem, and irregular forms ("paid", "pay") still do not match. Noise from extra part terms.
- **Tested:** 2026-12-20. Unit tests for codes, amounts, dates, list commas and soft hyphens. Keyword-only retrieval with it finds the gold page in the top 8 for 91 to 100 percent of answerable questions on the four sets. Paraphrase questions rank lower (stemming and embeddings are the open levers).
- **Tested (2026-12-20, real document):** the lack of stemming costs answers. For "What is my deductible?" the table headed "Deductibles" ranks 47th by keywords and 2nd by embeddings, so the combined rank is 11th, outside the top 8, and the question is refused. Asked with "deductibles" it ranks 2nd combined and is answered. Fixed by stemming (below).
- **Tested (2026-12-20, stemming):** keyword only, the six sets went from 53 to 55 of 58 passed, right page first 59% to 62%, MRR 0.74 to 0.77. Combined: 54 to 55 passed, MRR 0.80 to 0.81. All 72 bare ID lookups still rank first by keywords. On the real policy the deductible table went from 11th to 1st combined and the question is answered.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built and accepted (phase 3).
  - 2026-12-20: added stemming; was "no stemming". Evidence: the numbers above.

### D34. BM25 in NumPy, stored as files, rebuilt per ingest request
- **Status:** Accepted
- **Decision:** Okapi BM25 (k1 1.5, b 0.75) over each chunk's context prefix plus text. The index is NumPy arrays in `bm25.npz` with the chunks in `chunks.jsonl`, rebuilt once per `/ingest` request rather than updated in place.
- **Why:** The brief bans search libraries and vector databases and caps the corpus at 1,000 PDFs, so a full rebuild takes seconds and avoids update bugs.
- **Rejected:** Incremental index updates (more code, no benefit at this size). A SQLite full-text index (a third-party search engine in practice).
- **Cost:** Ingesting one file into a large store rebuilds everything. Fine under the size cap; revisit if ingestion time shows up in the harness.
- **Tested:** 2026-12-20. Hand-computed BM25 scores, save and load round trip, replace on re-ingest, restart, rebuild when the index file is missing. Ingesting the 45-file v1 corpus and the v2 corpora takes 2 to 10 seconds per scenario (the 10 seconds is OCR on text-less pages).
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built and accepted (phase 3).

### D35. OCR runs inside ingestion, only for pages with no text
- **Status:** Accepted
- **Decision:** Extend D10: ingestion OCRs each page flagged `needs_ocr` at 300 DPI and adds the text as paragraphs marked OCR. A missing Tesseract or low confidence makes the page "unreadable" and is reported, not fatal.
- **Why:** The v2 golden sets include scanned-page questions that cannot pass without it.
- **Cost:** OCR is slow (seconds per page) and runs on the request thread for now.
- **Tested:** 2026-12-20. Real Tesseract reads the generated scanned page (555-0178 is found); a fake reader covers low confidence, missing Tesseract and empty pages. A page where OCR returns nothing is counted blank, not unreadable.
- **History:**
  - 2026-12-20: proposed.
  - 2026-12-20: built and accepted (phase 3).

---

### D43. Remove headers and footers that run through one section only
- **Status:** Decided (the rule). Proposed (the value 3).
- **Decision:** Extends the repeated-line rule (D26, D32). A top or bottom margin line whose words (numbers ignored) appear on `section_repeat_min_pages` (3) or more pages at most one page apart is dropped. A copy set clearly larger than usual is the section's title on its first page and is kept. Lines with fewer than three letters are never dropped this way.
- **Why:** A section footer never reaches half of a long file, so the half-file rule missed it, and it became chunks holding only the header text.
- **Rejected:** Lowering `repeat_line_ratio` (no value fits both a 5-page section in a 73-page file and body lines that recur). Dropping every copy (removes the section's own heading).
- **Cost:** A sentence that really does recur at the edge of three neighbouring pages, in the same size, would be lost.
- **Tested (2026-12-20):** unit tests; a real 73-page public OSHA booklet, read locally and not added to the repo: 294 to 291 chunks and no header-only chunks left; keyword retrieval on the four sets unchanged.

---

### D45. Limits and clear errors for awkward input
- **Status:** Decided (the behaviour). Proposed (the numbers).
- **Decision:** A file that is not really a PDF is rejected, a password-protected one says so, a damaged one that could be repaired is ingested with a warning, a page is rendered for OCR at no more than `ocr_max_pixels` (40 million), and a question must be 1 to 2000 characters after trimming spaces.
- **Why:** Found by feeding the app awkward input. An image renamed to .pdf was passed to the image library; a truncated file lost pages silently; one very large page took 44 seconds and then failed the whole file; a 100,000-character question was accepted and would have been sent to a paid model.
- **Rejected:** Rejecting every repaired file (many working PDFs need a repair). Skipping OCR on large pages (drawings are large and worth reading).
- **Cost:** Text on a very large page is rendered at lower resolution and may be misread. A long pasted question is refused. An earlier test that sent about 22,000 characters was changed to send just under the limit.
- **Tested (2026-12-20):** tests in `tests/test_hardening.py`; also checked: empty, random bytes, 600 pages, a file over 50 MB.

---

## Retrieval

### D16. Hybrid search: keyword plus embeddings
- **Status:** Proposed
- **Decision:** Run BM25 and embedding search on the rewritten query and merge the results.
- **Why:** Embeddings find paraphrases but blur exact codes and numbers. Keyword search finds exact terms such as form numbers, clause numbers and amounts. The brief also asks how the two are combined.
- **Rejected:** Embeddings only (misses exact terms). Keywords only (misses paraphrases).
- **Cost:** More code and a second index. To be justified by running the test set three ways: keywords only, embeddings only and hybrid.
- **Tested (2026-12-20):** `retrieval_mode` is a setting (`keywords`, `embeddings`, `hybrid`). With a fake embedder that knows one synonym group, `tests/test_retrieval.py` shows keyword search returns nothing for "car" while hybrid finds the "automobile" passage. This proves the plumbing, not the quality of Mistral embeddings: that waits for `tools/smoke_real.py` and a real-key harness run.

### D17. Merge with reciprocal rank fusion, k=10
- **Key decision:** built for input we cannot predict. Users word questions their own way, so search must not depend on them using the document's terms.
- **Status:** Decided (the method and the lean). Proposed (the value 10).
- **Decision:** Score each chunk as 1/(10 + rank) in each list and add the scores.
- **Why:** BM25 and cosine scores are on different scales, so only ranks are used. The assumption about users sets the value: they are non-technical, have not read the whole document, will describe things in other words than it uses and will rarely type exact terms. Then one of the two searches is often blind, and agreement between them is a weak signal. A low k lets each search's best pick survive; keyword search still carries the cases where someone does type an ID.
- **Rejected:** k=60, the usual default (rewards agreement; lost more everyday-word questions, see History). A weighted sum of normalized scores (best on right page first, but adds a weight to choose). Taking turns between the lists (right ID first only 27 of 72 times). Counting meaning twice (worse on IDs). Meaning only (found 34 of 72 IDs in the top 5).
- **Cost:** When one search is confidently wrong, its bad pick gets through more easily. Many near-identical passages, such as two editions of a form, get less help from agreement. Ignores how strong a match is.
- **Tested (2026-12-20):** synthetic documents, real embeddings. k=60 against k=10: everyday-word questions 9 against 11 of 13 in the top 8; bare IDs ranked first 68 against 70 of 72, all 72 in the top 5 both times; test questions 55 of 58 both times. The sets are small, the everyday-word questions were written by the builder, and the value was chosen on them, so treat it as a starting point to check with real users' questions.
- **History:**
  - 2026-12-19: k=60.
  - 2026-12-20: changed to 10 for the assumption about users above, with the numbers above. Ten ways of merging were compared, including the weighted sum that had not been tried.

### D18. Rerank: deduplicate first, add a model rerank later
- **Status:** Proposed
- **Decision:** The first version removes duplicates and near-duplicates (such as an older version of the same text) and keeps the top 5 by fused rank. A language-model rerank is the planned upgrade.
- **Why:** A cross-encoder reranker needs an extra model or library. A simple step gets most of the value first.
- **Cost:** Weaker ordering until the upgrade.
- **History (2026-12-20):** Narrowed to dropping only exact repeats of the same text within one file (whitespace ignored). Near-duplicates are kept on purpose: two editions of a form often differ by a single number, and dropping one would hide the answer. The same text in two different files is also kept. Tested in `test_exact_repeats_in_one_file_are_dropped_but_other_files_and_near_copies_stay`. The "top 5" is now `retrieval_top_k` (8).

### D19. Intent check and query rewrite use a small model
- **Status:** Proposed
- **Decision:** A small Mistral model labels each message as chit-chat or a knowledge question, and rewrites the question to stand alone using chat history while keeping codes and numbers unchanged. When unsure, search.
- **Why:** Greetings should not trigger a search, and follow-up questions like "and for level 4?" need context to be searched well.
- **Rejected:** Keyword rules for intent. Searching on the raw question.
- **Cost:** Two extra model calls per query, and some misclassification.
- **History (2026-12-20):** Built as one small-model call returning JSON (intent, policy type, a reply for small talk, the standalone question), not two calls. It also carries the policy decision (D38). The last `history_turns` (6) turns are sent. Any failure (API error, unreadable JSON, empty rewrite, unknown policy type) searches the original question, so a broken classifier cannot block a question. `intent_check` can be switched off.
- **Tested (2026-12-20, scripted model only):** routing for each branch, rewrite used for search and prompt, history cut, all fallbacks; deliberate breaks fail tests. How well the real small model classifies and rewrites is unverified.
- **Tested (2026-12-20, real models):** a greeting skipped search and a follow-up was rewritten and answered. `tools/e2e_check.py`, two sample PDFs, one question per path. Accuracy over many messages is not measured.

---

## Answering

### D20. Answers cite sources and use only the retrieved text
- **Status:** Proposed
- **Decision:** The prompt lists numbered sources, instructs the model to answer only from them and cite each claim, and runs at temperature 0.
- **Why:** Trust depends on being able to open the cited page and check.
- **Cost:** Longer prompts.
- **Tested (2026-12-20, scripted fake model only):** sources are numbered from 1 with file, pages and section; citations are built from the `[n]` marks, so a number that was not a source is dropped and noted; an answer with no valid citation is withheld as a refusal (an uncited answer cannot be checked); several marks on one page give one citation; `ingested_at` comes from the chunk. Whether the real model follows the format is unverified (`tools/smoke_real.py` and the harness).
- **Tested (2026-12-20, real models):** the answerable questions returned the expected fact with a citation of the right file. `tools/e2e_check.py`, two sample PDFs, one question per path.

### D21. Refuse below a similarity threshold
- **Status:** Proposed (planned, not in the first version)
- **Decision:** If the best retrieved chunks fall below a set raw embedding similarity, skip generation and return "insufficient evidence".
- **Why:** Without it, the model may answer from general knowledge when the documents say nothing. The brief lists this as an extra feature.
- **Cost:** Some answerable questions are refused. A near-miss question with matching keywords can still pass, so an evidence check is the second layer. The value is a per-scenario setting tuned on the test set.
- **History (2026-12-20):** Built. With embeddings, the best similarity among the retrieved chunks is compared with `refuse_similarity` (default 0.5, a guess for `mistral-embed` that has not been checked against it). Without embeddings the fallback is `refuse_keyword_coverage` (default 0.5): the idf-weighted share of the question's non-filler terms found in the best chunk. Refusals skip the model call and keep `retrieved`. The model can also refuse by replying `INSUFFICIENT_EVIDENCE`; that reply wins even if it carries citations. Both defaults must be tuned on real runs before they are trusted.
- **Tested (2026-12-20):** threshold edges, the best chunk counting, filler words ignored, no model call on weak evidence; deliberate breaks of the comparison, the marker check and the citation mapping each fail tests.

### D22. Evidence check on the answer
- **Status:** Proposed (planned)
- **Decision:** A second model pass checks each answer sentence against the sources and flags unsupported ones.
- **Why:** Catches claims the sources don't support.
- **Cost:** Extra latency and cost, and the check can itself be wrong. Report its measured miss rate instead of treating it as a guarantee.
- **History (2026-12-20):** Built as a flag, not a gate. A small-model pass lists claims the sources do not support; they are returned in `unsupported_claims` and a note, and the answer is kept. Refusing or rewriting on its say-so is not done because its miss rate is unknown. Runs only on answers that were not refused; `evidence_check` setting. A reply that cannot be read gives the note "evidence check could not run".
- **Tested (2026-12-20, scripted model only).**

---

### D41. Mistral models: medium for answers, small for intent, rewrite and evidence check
- **Status:** Decided
- **Decision:** `large_model` is `mistral-medium-latest`, `small_model` stays `mistral-small-latest` and `embed_model` stays `mistral-embed`.
- **Why:** On 2026-12-20 the models list for the project API key had no Mistral Large. Medium was the strongest general chat model it listed. The small tier stays because intent, rewrite and the evidence check run on most queries and cost matters there.
- **Rejected:** `mistral-large-latest`, the earlier setting: not in the key's models list. Medium for every step: more cost and latency per query with no evidence yet that it is needed.
- **Cost:** A Large model, if it becomes available, might answer better. Not tested.
- **Tested (2026-12-20):** `tools/smoke_real.py`: all three names are in the models list, but the embedding and chat calls returned HTTP 402 `billing_no_api_budget_configured`. Fixed by turning on billing (below).
- **Tested (2026-12-20, real models):** with billing on, the embedding, small and medium models all answered, and `tools/e2e_check.py`, two sample PDFs, one question per path. passed. Quality has not been compared between models.
- **History:**
  - 2026-12-20: `large_model` was `mistral-large-latest`; changed because the key's models list does not include it.

---

### D42. The chat page shows search results when no answer can be generated
- **Status:** Decided
- **Decision:** On a 503 (no key) or 502 (model call failed) the page repeats the question with `retrieval_only` and shows up to three passages with file and page, labelled as search results and not an answer. The raw error sits under "Technical details".
- **Why:** Opening the page without a working key showed only "Use retrieval_only: true to search", which a page user cannot do. Search works without a model.
- **Rejected:** Keeping the bare error. Returning passages from `/query` itself on failure: it would hide failures from API callers and the harness.
- **Cost:** A second request after a failure. The passages have not passed the refusal threshold, so they may not contain the answer.
- **Tested (2026-12-20):** in a browser with no key: upload of a PDF with a scanned page, question, passages shown.

---

## Settings and testing

### D46. Keep PyMuPDF below version 2
- **Status:** Decided
- **Decision:** `requirements.txt` pins `pymupdf>=1.24,<2`.
- **Why:** On 2026-12-20 a fresh install on Python 3.11 pulled PyMuPDF 2.3. It read a borderless table differently (one test failed) and installed `pymupdf4llm`, `pymupdf-layout`, `onnxruntime` and `networkx`. The first is a library made for RAG, which the brief's "no external library for search or RAG" rule makes risky even unused.
- **Rejected:** Moving to 2.x now and updating the test: the extraction rules were built and measured on 1.x.
- **Cost:** No layout model, and later fixes in 2.x are missed.
- **Tested (2026-12-20):** clean install on Python 3.11 with the pin: PyMuPDF 1.28.2, 264 tests pass, none of the extra packages installed.

### D44. Harder questions live in their own test sets
- **Status:** Decided
- **Decision:** `construction_hard` (17 questions) and `insurance_hard` (16) ask reworded, unanswerable, small-talk and policy questions over the v1 corpora. They have their own dev and holdout splits.
- **Why:** The first sets had few refusal, small-talk and policy questions. Separate files keep earlier results comparable.
- **Rejected:** Adding to the v1 files (every earlier number would change meaning).
- **Cost:** More paid calls per full run (91 questions instead of 58). The questions were written by reading the documents, by the same hand as the fixes, so they are not an independent test.
- **Tested (2026-12-20):** validation passes; perfect answers score 17 of 17 and 16 of 16. Keyword retrieval finds the right page for only 6 of 11 reworded questions (misses CH03, CH05, CH06, IH01, IH05). Nothing was tuned to them: they are the bar for search by meaning. Refusals, small talk and policy questions need a model and are not yet measured.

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

### D36. Embeddings are cached by chunk hash and stored next to the index
- **Status:** Accepted
- **Decision:** Each chunk's vector is keyed by the SHA-1 of its embed text (context prefix plus text). Vectors are stored in `embeddings.npz` under the data folder, unit length, so cosine similarity is a dot product. A re-ingest embeds only chunks whose text is new, and vectors for chunks that no longer exist are dropped when saved.
- **Why:** Embedding is the slow, paid step. Editing one file should not re-embed all of them, and a restart should not call the API.
- **Rejected:** Keying by file and chunk number (breaks when chunking shifts). A vector database (not allowed).
- **Cost:** Changing the context-prefix format re-embeds everything, which is correct.
- **Tested (2026-12-20):** reuse without new calls, partial re-embed after a file change, survival across restart, and progress kept after a mid-way failure (`tests/test_retrieval.py`).
- **Tested (2026-12-20, real models):** embedding and search by meaning ran against the real API with every chunk embedded. `tools/e2e_check.py`, two sample PDFs, one question per path.

### D37. Embedding failure never breaks search
- **Status:** Accepted (against a fake client)
- **Decision:** With no API key, a failed embedding call, or chunks not yet embedded, search falls back to keywords and says so in `notes` on the response. `/ingest` returns `embedded_chunks`, `total_chunks` and `warnings`. The Mistral client retries 408, 409, 425, 429 and 5xx with exponential backoff and honors `retry-after`; it does not retry 401.
- **Why:** The service should degrade, not fail, and the caller should be told when it has.
- **Cost:** Quality silently drops to keyword level unless `notes` is read; the chat UI will show the note.
- **Tested (2026-12-20):** `tests/test_fusion_client.py` and `tests/test_retrieval.py` with a fake and a scripted transport.

### D38. Policy requests are declined with fixed text, decided by the intent call
- **Status:** Accepted (scripted model only)
- **Decision:** The intent call labels a message as personal-data (pii), legal-advice or medical-advice. Those get `refused: true`, `refusal_reason: "policy"` and fixed wording that says it is not legal or medical advice, with no search and no citations. Asking what a document says about a legal or medical topic is a normal question.
- **Why:** The fixed text also satisfies the harness's disclaimer rule, and the model cannot talk itself into giving advice.
- **Cost:** Borderline wording will be misrouted either way. The prompt says "when unsure, question", so the error leans toward answering from the documents.
- **Tested (2026-12-20, real models):** a medical-advice question was refused as policy. Legal and personal-data requests were not tried.

### D39. Conflicting editions are handled by the answer prompt only
- **Status:** Proposed (not verified)
- **Decision:** The answer prompt tells the model to state both values and name the source of each when sources disagree. There is no separate conflict detector.
- **Why:** The retrieval keeps near-duplicate chunks of different editions (D18), so both values reach the model. Detecting disagreement in code would need claim extraction.
- **Cost:** Depends on the model following the instruction. Check with the harness conflict questions on a real run.

### D40. The chat page is one static file served by the app
- **Status:** Accepted for the code; not yet looked at in a browser
- **Decision:** `app/static/index.html`, plain HTML, CSS and JavaScript with no build step and no libraries, served at `/`. It uploads PDFs (drag and drop or picker) and shows per-file results and warnings, lists documents (`GET /documents`), and shows chat with clickable citations that open the cited passage. Chat history (last 12 turns) is kept in the page and sent with each question. All text from the server is inserted as text, never as HTML.
- **Why:** The brief asks for a prototype that can be tried; a build toolchain would be more than this needs.
- **Cost:** No login, no streaming (the answer appears when complete), history lost on reload. Tests check that the page is served, that every element the script looks up exists, that it only calls real endpoints, that the script parses (Node), and the log lines. Layout and behaviour are unverified until opened in a browser.
- **Logging:** each `/ingest` and `/query` writes one JSON line to the `rag` logger (question, intent, refused, counts, tokens, notes, milliseconds). The question text is logged, so treat the log as containing document-related data.

---

### D47. A six-question check before any paid test run
- **Status:** Decided
- **Decision:** `python -m tools.e2e_check` runs first whenever the key, the models or the pipeline change. The full harness sets run only after it passes, when quality is being measured.
- **Why:** Calls are paid. Proving that every step runs needs a few calls, not every question.
- **Rejected:** Running the harness every time (every question, each up to four model calls). Relying on `smoke_real` (it checks the models and search, not answers, intent, refusals or follow-ups).
- **Cost:** It says nothing about quality, and six questions cannot catch a problem that only some documents trigger.
- **Tested (2026-12-20):** passes against the fake client; stops after one call on a billing error.
- **Tested (2026-12-20, real models):** passes with the real models. The questions used 10,190 input and 373 output chat tokens.

---

### D48. Read numbers drawn as pictures
- **Status:** Decided (the behaviour). Proposed (the sizes and counts).
- **Decision:** A small image just left of a text line is read with OCR, digits only. The numbers are used when at least 3 are found and they increase through the document. One unread picture between two numbers with exactly one missing gets that number. A number joins the heading just above it; with no heading there it starts its own section.
- **Why:** Found by running a real 58-page bylaw document (read locally, not added to the repo). Its clause numbers are visible on the page but are tiny images, so text extraction never saw them, and the clause IDs this system is built to find were missing. OCR ran only on pages with no text, which assumed a page is either all text or all scan.
- **Rejected:** OCR on every page (slow, and it can misread text that is already exact). Inventing numbers by counting headings (would cite numbers the document may not have).
- **Cost:** Needs Tesseract; without it the numbers stay missing. About one extra OCR call per distinct picture. Only digits: lettered or roman numbers drawn as pictures are not read. Pictures in a right-hand column or in the middle of a line are only caught if a line sits to their right. Files already indexed must be removed from the index and ingested again.
- **Tested (2026-12-20):** unit tests with generated picture numbers. On the real document the headings now carry exactly 1 to 54 in order, and a bold sub-heading no longer covers the clauses that follow it. Two things had to be fixed on the way: OCR read 53 of 54 until each picture was scaled to 48 pixels high, and every picture shares one block of colour (the digit's shape is in a mask), so results must be cached by the rendered picture, not the stored image.
- **History:**
  - 2026-12-20: first version.

---

### D49. A list in large type is not a set of headings
- **Status:** Decided (the behaviour). Proposed (the value 3).
- **Decision:** Three or more large-type headings of one level with no text between them become body text.
- **Why:** On the real bylaw document, the cover lists past amendments in large type. Each line was read as a heading, and the last one, a registration number, became the parent of 99 of 100 chunks. The list's own text reached no chunk.
- **Rejected:** Refusing headings that are mostly digits (the planned fix): the label would have moved to the line above. Applying the rule to bold body-size titles too: on the same document it removed two real clause titles.
- **Cost:** A real stack of three large headings with no text between them (book, part, chapter) loses its levels, though the words stay searchable. A list of fewer than three lines is not caught.
- **Tested (2026-12-20):** unit tests. On the real document no chunk sits under the registration number, and all 54 numbered headings remain.
- **History:**
  - 2026-12-20: first version.

---

### D50. Read tables ruled only with horizontal lines
- **Status:** Decided (the behaviour). Proposed (the numbers).
- **Decision:** Where horizontal lines at least half the page wide enclose rows of text, read them as a table: one row per band, cells split at wide gaps. Each table is its own chunk with its first header cell in the section path. Prose between divider lines is not a table.
- **Why:** On a real home insurance policy (read locally, not added to the repo), the declarations pages state the limits, premiums and deductibles in tables with no column borders. The table finder saw none, and they became one block with one value per line.
- **Rejected:** PyMuPDF's text-position setting for columns (split words apart on the same pages).
- **Cost:** A list separated by rules, with short entries in two columns, will be read as a table. Cell positions are lost when a row has fewer cells than the header. Files already indexed must be removed from the index and ingested again.
- **Tested (2026-12-20):** unit tests; keyword scores on the six sets unchanged; six other real documents chunk exactly as before. On the policy, eight tables are now read by rows. With real models "What are my deductibles?" ranks the deductible table second and is answered correctly with its page. "What is my deductible?" is still refused: see D33.
- **History:**
  - 2026-12-20: first version.

---

### D51. Take top-level headings from the PDF's own outline
- **Status:** Decided (the behaviour). Proposed (the minimum of 3 entries).
- **Decision:** When a PDF has an outline (bookmarks) with at least 3 entries in page order, and at least 80% of them have their title words on the page they point to, its entries are the top heading levels, and headings found by type nest under them. Bookmarks that point backwards are dropped. Ingestion logs the share of chunks under the widest heading.
- **Why:** On a 1,644-page public project manual, ranking headings by type size across the file gave 25 levels. Specification section titles ranked last, so one stray 16 pt line stayed the parent of 1,507 of 3,157 chunks. The outline lists those sections.
- **Rejected:** Ranking lines that start with Chapter, Section, Article or Part above larger type (built and measured, see History). Removing any heading that covers a large share (a guess). A parsing library such as Docling or PyMuPDF4LLM (the fault was in our ranking, not in reading text; compare them on the same score if unseen files do badly).
- **Cost:** An outline that is only slightly wrong, or too coarse, can still be trusted. **Files without an outline are not helped at all.** Files already indexed must be removed and ingested again.
- **Tested (2026-12-20):** 14 public construction and flood insurance files (not in the repo), 13 with outlines. With the outline ignored, 51% of outline headings were detected and 29% of chunks sat under the right section. With it used, 99% and 95%, but that is close to true by construction and is **not an accuracy result**; it shows entries are being placed. The 1,507-chunk runaway heading is gone. The question-set documents, bylaws and rules chunk exactly as before; the home insurance policy has an outline, so its headings changed (same chunk count). Unseen documents are not scored yet.
- **Tested (2026-12-20, the check):** on 13 files with usable outlines, real entries were confirmed 99% to 100%. The same outlines deliberately shifted were rejected at 80% in 10 of 13 files (1 page off), 10 of 13 (3 pages) and 12 of 12 (10 pages). At 50%, the first value tried, only 1, 6 and most were rejected. Misses happen where title words recur on neighbouring pages. The value was chosen on these files.
- **History:**
  - 2026-12-20: first version. Division-word ranking was tried with the outline ignored: recall unchanged at 51%, right section down from 29% to 23%, and most question-set documents chunked differently, so it was removed.
  - 2026-12-20: the first rule ignored any outline with a page out of order, which threw away two usable outlines (a claims manual and a commentary). It now drops only the stray entries.

---

### D52. Tolerate wrong structure: shorten heading labels; neighbouring passages rejected
- **Status:** Decided (short labels; no neighbours). Proposed (2 levels).
- **Decision:** A passage's label is the document title plus its nearest 2 headings. The model gets the search results only, not the passages beside them: neighbours were tried and rejected.
- **Why:** Headings cannot be read reliably from every PDF. Short labels limit the damage from a wrong one.
- **Why neighbours were tried:** across 17 real documents, 2,852 of 8,770 passages (33%) are under 200 characters, too little to hold a whole answer.
- **Why neighbours were rejected:** 2 more of 58 questions had all their facts in front of the model, for 24% more input on every question, and no answer was shown to improve. The top 6 results alone matched the top 8, so the gain is within what these small documents can tell apart.
- **Rejected:** Neighbouring passages (above; the code is in commit 0d7c6ce). Perfecting heading detection. Sending 11 results instead of 8 (tested below: less gain for more tokens). Neighbours for all 8 results.
- **Cost:** Useful context from higher headings is lost. Files already indexed must be ingested again.
- **Tested (2026-12-20, labels):** keyword scores on the six sets unchanged (55 of 58, same ranks). On the project manual with the outline off, the stray heading fell from 1,507 labels to 320. On one addendum it stayed at 371.
- **Tested (2026-12-20, neighbours, no model calls):** made-up documents, keyword search, 58 questions. Measured whether every needed fact is in the text the model would get, not whether it answers correctly.

  | Sent to the model | Facts present | Input tokens per question (estimated) |
  | --- | --- | --- |
  | Top 8 | 55 of 58 | 1,500 |
  | Top 8 plus neighbours of 3 | 57 of 58 | 1,850 (+24%) |
  | Top 11 | 56 of 58 | 2,100 (+40%) |
  | Top 3 | 51 of 58 | 610 |
  | Top 3 plus neighbours of 3 | 53 of 58 | 970 |
  | Top 6 | 55 of 58 | 1,120 |

  Two questions is a small difference, and the top 6 alone matched the top 8 at lower cost, so these small documents cannot settle it.
- **To revisit:** on questions about real documents, neighbours would have to produce more correct answers than the same number of extra search results, enough to justify the tokens.
- **History:**
  - 2026-12-20: built and switched on for 3 results, then switched off the same day until proven.
  - 2026-12-20: rejected and removed. The owner judged the gain too small for the cost, on the numbers above.

---

## Open questions

1. **Wrong answer or unnecessary refusal: which is worse?** Assumed "wrong answer is worse" for both scenarios. Insurance may deserve a looser answer because an adjuster reviews every result.
2. **Response-time target.** Assumed under 6 seconds with the evidence check always on. Not confirmed.
3. **Three-way response.** Answer, show "closest passages, not confirmed", or refuse. Raised in planning, not adopted.
4. **How we prove it works.** Two golden sets and a generality check are assumed, not confirmed.
5. **Table handling.** Tables are kept whole where detected. How far to go on borderless tables is undecided.
6. **Mistral model names.** Resolved on 2026-12-20 against the models list for the API key: see D41.
7. **Parser question for the recruiter.** Confirm that a PDF parser and an OCR engine are allowed under "no external library for search or RAG".

# RAG take-home: requirements and validation plan

Dec 19, 2026 · @Sheldan Manansala

## Scope, evaluation scenarios and assumptions

The system is a general-purpose question-answering backend: anyone can load their own PDFs through the ingestion API and ask questions that are answered from those documents with citations. Two evaluation scenarios, a construction project assistant and an insurance claims and policy assistant, are used only to justify the tradeoffs and to build the test sets; both run on the same code with different settings.

- **Corpus:** any PDFs a user loads through the API, designed for a cap of under 1,000 files (roughly 80,000 chunks, estimated at 40 pages per file), mostly text-based, with some tables and some scanned pages.
- **Users:** non-technical staff asking natural-language questions about their own documents.
- **Stack constraints from the take-home:** FastAPI, the Mistral AI API, no external search or RAG libraries, and no third-party vector database (bonus).
- **Deliverable:** a GitHub repo with README, ingestion and query endpoints, a chat UI and a clean commit history. Repo: https://github.com/smanansala/stackai-take-home (not yet reviewed).

**Design rule: no domain-specific logic.** Prompts, chunking, retrieval and thresholds contain no industry-specific terms and make no assumption about document type. Anything that varies by corpus, such as the refusal threshold or chunk size, is a setting, not hard-coded.

### Problem and impact

**A. Construction project assistant**

Problems

- Slow to search: answers are buried in thousands of pages.
- Inconsistent answers: people rely on memory or read different documents.
- Time pressure: crews wait while someone looks.

Impact

- Idle crews and schedule delays.
- A wrong clause means rework or a safety incident.
- A fast, cited answer removes the wait and the guesswork.

**B. Insurance claims and policy assistant**

Problems

- Slow to search: coverage is spread across policy forms, state variants and endorsements.
- Inconsistent answers: staff read different versions or ask different specialists.
- Time pressure: customers are waiting on their claims.

Impact

- A wrong coverage answer means a wrongful denial or an overpayment.
- Slow answers delay payment to customers.
- A cited answer speeds up routine checks, so specialists can focus on hard cases.

**Evaluation scenarios.** Both scenarios put accuracy ahead of speed. They differ in how costly a wrong answer is and in what makes the documents hard, which is why each gets its own test set and settings.

| Aspect | A: Construction project assistant | B: Insurance claims and policy assistant |
| --- | --- | --- |
| Users | Site managers and project engineers | Claims adjusters, underwriters and customer service staff |
| Corpus | Specs, safety manuals, subcontracts, RFIs | Policy forms by product, state and year; endorsements and riders; claims handling guidelines; regulatory bulletins |
| Example question | “What is the required rebar spacing for the level 3 slab?” | “Does the 2023 homeowners form cover water damage from a burst pipe, and does the Ohio endorsement change that?” |
| Cost of a wrong answer | Rework, schedule delay, safety incident | Wrongful denial or overpayment, bad-faith complaint, regulatory attention |
| What makes it hard | Exact codes, tables, scanned drawings | Endorsements that override the base form, state and year variants, exclusions with exceptions |
| Accuracy versus speed | Accuracy first; a few seconds is fine | Accuracy first, stricter than construction; a slower cited answer is fine because an adjuster reviews before acting |
| Extra needs | Table values | Form, state and version on every citation; no coverage decisions or legal conclusions; a log of each query |

**Assumed answers (not confirmed; change any of them):**

| Question | Assumption |
| --- | --- |
| Which failure is worse: wrong answer or unnecessary refusal? | Wrong answer is worse. Strict threshold, accept more refusals. |
| Response-time target | Under 6 s end to end, evidence check always on. |
| Scanned pages and tables | Pages with no extractable text are read with free OCR (Tesseract) and marked as OCR in citations. Pages OCR cannot read reliably are flagged and reported. |
| How we prove it works | Two golden sets of about 25 questions each, one per scenario, with fixed metrics, plus a generality check (see Validation plan). |
| How users ask | Non-technical users who have not read the whole document: they describe things in their own words and rarely type IDs or exact terms. Search leans towards each method’s best pick (D17). |
| Corpus size | Under 1,000 PDFs in total. Ingestion is batched and resumable because embedding about 80,000 chunks through the API takes real time and may hit rate limits. |

## Tradeoff priorities

Accuracy and faithfulness rank first, latency second and cost third, because in both evaluation scenarios a wrong answer costs far more than a few extra seconds: rework or a safety incident on a construction project, a wrongful denial, bad-faith complaint or legal exposure in insurance claims. Scenario B is the stricter case, so its settings lean harder toward caution and tolerate more latency (see Quality targets).

| Priority | Decision | What we give up | Why it is acceptable |
| --- | --- | --- | --- |
| 1. Faithfulness | Refuse below a similarity threshold; evidence check on every answer | Some answerable questions get “insufficient evidence” | A refusal costs a phone call; a wrong answer costs rework, a safety incident or a wrongful claim decision |
| 2. Retrieval quality | Hybrid search (BM25 plus embeddings) merged by reciprocal rank fusion, then rerank | More code and an extra rerank step | Clause numbers, codes and part numbers need exact match; paraphrases need semantics |
| 3. Latency | Target under 6 s with query rewrite, rerank and evidence check | Slower than a plain chat answer | Users accept seconds for a cited answer |
| 4. Cost | Small Mistral model for intent, rewrite and evidence check; larger model (`mistral-medium-latest`, D41) for the answer | Two model tiers to configure | Most calls are cheap; spend goes where accuracy is decided |
| 5. Scope | Real text first; free OCR only on pages with no text | OCR can misread characters, and drawings with little text stay hard to search | Local Tesseract costs nothing; OCR pages are marked and low-confidence pages are flagged |
| 6. Simplicity | Own BM25 and cosine similarity in numpy; index persisted to disk | Sized for under 1,000 PDFs, not for millions of chunks | At about 80,000 chunks the embeddings take roughly 330 MB in memory and brute-force search stays fast, so no approximate index is needed |

## Functional requirements

Each requirement traces to a line in the take-home spec so the team can check coverage at a glance.

| ID | Requirement | Spec source |
| --- | --- | --- |
| F1 | Ingestion endpoint accepts one or more PDFs and returns per-file status (pages, chunks, pages read by OCR, pages that could not be read) | Data ingestion |
| F2 | Text extraction and chunking keep file name and page number for every chunk; considerations written in the README | Data ingestion |
| F3 | Intent detection: greetings and chit-chat skip retrieval; knowledge questions trigger it | Query processing |
| F4 | Query rewrite makes the question standalone using chat history and keeps exact codes and numbers unchanged | Query processing |
| F5 | Hybrid retrieval: own BM25 plus embedding cosine similarity, merged by reciprocal rank fusion; the README explains the merge | Semantic search |
| F6 | Rerank and deduplicate candidates; keep top k for the prompt | Post-processing |
| F7 | Refuse with “insufficient evidence” when top chunks fall below the similarity threshold | Additional features |
| F8 | Generation from a prompt template with numbered sources; every claim carries a citation (file, page) | Generation, additional features |
| F9 | Answer templates switch by intent; lists and tables use structured output | Additional features |
| F10 | Evidence check scans answer sentences and flags unsupported claims | Additional features |
| F11 | Refusal policies: PII requests refused; legal and medical questions get a disclaimer | Additional features |
| F12 | Query endpoint returns answer, citations, retrieved chunks, intent and latency so tests can inspect them | Deliverable |
| F13 | Chat UI with upload panel and visible citations | Deliverable |
| F14 | Index persists to disk with no third-party vector database | Bonus |
| F15 | Domain-agnostic pipeline: any PDFs loaded through the ingestion API work with no code or prompt changes; corpus-dependent values are settings | Design intent |
| F16 | Every query is logged with the question, retrieved sources, answer, intent and time, so answers can be audited later | Scenario B need |
| F17 | Every citation shows file, page and ingestion date; when retrieved sources conflict, the answer says so instead of blending them | Scenario B need |
| F18 | README.md in the repo explains the system design and considerations (this section), with a diagram, and how to run it | Deliverable |

## Design considerations

Every pipeline stage has one recorded decision, the alternatives we rejected and the cost we accept. The take-home asks for these considerations in writing, so the repo README repeats this section.

### Chunking strategy

We use structure-aware chunking with a size cap and a small overlap, falling back to a sentence window when a PDF has no usable structure.

1. **Extract per page** with PyMuPDF (free and open source under AGPL), keeping text blocks and font sizes. Remove lines that repeat on most pages (headers, footers, page numbers).
2. **Split on structure first.** Detect headings from font size or weight and split on headings and paragraphs. Never cross a heading boundary.
3. **Pack paragraphs to a target size** of about 500 tokens with a hard cap near 600. A paragraph over the cap is split at sentence boundaries, never mid-sentence.
4. **Overlap 10 to 15 percent** (about 50 to 75 tokens), carried over as whole sentences.
5. **Keep tables whole.** Each table is its own chunk, written as text with its header row repeated. A long table splits into row groups, each repeating the header.
6. **Prefix every chunk with context:** file title and heading path, for example “Homeowners Form 2023 > Section I Coverages > 4. Water damage”. The embedding and the BM25 index both use the prefixed text.
7. **Fall back gracefully.** With no detectable headings, use a sliding window over sentences at the same size and overlap. Pages with no extractable text go to OCR (see OCR for pages with no text) and are then chunked like any other page.
8. **Store metadata** on every chunk: file, start page, end page, heading path, chunk index and ingestion date.

Target size, cap and overlap are settings, so each scenario can tune them. The golden set compares 250, 500 and 800 tokens to justify the default.

| Consideration | Why it matters | Cost we accept |
| --- | --- | --- |
| Chunk size | Small chunks retrieve precisely but lose context; large chunks dilute the embedding with unrelated text | About 500 tokens is a starting point, tuned on the golden set |
| Overlap | Protects answers that straddle a boundary | About 10 to 15 percent more chunks, roughly 90,000 instead of 80,000 at the cap |
| Tables | A value without its column name is misleading | Repeated headers add tokens; table detection can miss on messy PDFs |
| Context prefix | Short chunks make no sense alone | Slightly higher embedding cost |
| Heading detection by font | Works on most structured documents | A heuristic; the sentence-window fallback covers the misses |

**How we test chunking:** no chunk splits a table row from its header; every chunk has a page range and heading path; no chunk exceeds the cap; and the golden set includes questions whose answers sit near a chunk boundary.

### OCR for pages with no text

Pages with no extractable text are read with OCR, and only those pages. Real text stays the first choice because it is exact.

1. **Detect:** a page with fewer than a set number of characters (default about 20) counts as having no text.
2. **Render and read:** PyMuPDF renders the page to an image at about 300 DPI and Tesseract (free, open source, run locally) reads it.
3. **Check confidence:** Tesseract reports a confidence per word. A page below a set average confidence (default about 60) is flagged as unreadable and not chunked.
4. **Mark the result:** chunks from OCR carry an `ocr` flag, and the citation shows it so the user knows to verify the page.
5. **Leave codes alone:** the text cleanup that fixes hyphenation never edits tokens containing digits.

The thresholds are settings to tune on the test set.

| Consideration | Why it matters | Cost we accept |
| --- | --- | --- |
| Free local engine | Costs nothing and keeps documents on the machine | Lower accuracy than a paid hosted OCR, especially on tables and poor scans |
| OCR only where needed | Avoids slow, error-prone reading of pages that already have exact text | A page with a little real text and a scanned body can be mistaken for text |
| Misread characters | An O for a 0 or an l for a 1 can change a code or an amount | OCR chunks are marked, and the citation prompts a check |
| Speed | OCR takes seconds per page, so many scanned pages slow ingestion | Run OCR in the background with the batch and resume logic |
| Setup | Tesseract is a system program, not a Python package | One more install step in the README |

A hosted OCR service such as Mistral’s would read tables better but costs per page, so it is the upgrade path, not the default.

### Decisions by stage

| Stage | Decision | Alternatives rejected | Cost accepted |
| --- | --- | --- | --- |
| Extraction | Per-page text with PyMuPDF; OCR with Tesseract on pages with no text | OCR every page; one text dump per file | OCR is slower and can misread characters, so OCR text is marked and checked |
| Intent detection | Small Mistral call labels the message as chit-chat or knowledge question; when unsure, retrieve | Keyword rules; always retrieve | One extra call per query; some misclassification |
| Query rewrite | Small model makes the question standalone from chat history and keeps codes and numbers verbatim | Embed the raw question; multi-query expansion | One extra call; expansion left for later |
| Retrieval | Own BM25 plus cosine similarity over embeddings, merged by reciprocal rank fusion with k=10 (D17) | Weighted score sum; embeddings only; keywords only | RRF ignores score size, so a very strong match is not boosted |
| Rerank | Deduplicate and keep the top 5 by fused rank; an LLM-based rerank is the planned upgrade | A cross-encoder (needs an extra model or library) | Weaker ordering until the upgrade |
| Refusal | Return “insufficient evidence” when the best chunks fall below a similarity threshold, set per scenario | Always answer; ask the model to self-judge | Some answerable questions refused |
| Generation | Numbered sources in the prompt, answer only from them, cite each claim, temperature 0 | Free-form answers; no citations | Longer prompts; occasional over-short answers |
| Evidence check | A second model pass checks each answer sentence against the sources and flags unsupported ones | Trust the first answer | Extra latency and cost; the check can itself err |
| Index | NumPy arrays and JSON on disk, brute-force search | A third-party vector database; an approximate index | Sized for under 1,000 PDFs, not millions of chunks |

## Quality targets

The build passes when it meets every target on the golden set of the scenario being tested. The first table is scenario A; the second shows where scenario B is stricter. These numbers are proposals to be agreed before building, then fixed so we cannot tune the test to the result.

| Metric | Definition | Target |
| --- | --- | --- |
| Retrieval hit rate at 5 | Share of answerable questions where a correct source chunk is in the top 5 | 85% or higher |
| Exact-code retrieval | Same measure, for questions that hinge on a code, part number or clause ID | 95% or higher |
| Citation accuracy | Share of cited (file, page) pairs that truly support the sentence | 95% or higher |
| Unsupported claims | Answers containing a sentence not backed by the retrieved chunks, after the evidence check | 0 on the golden set |
| Correct refusal rate | Out-of-scope or unanswerable questions that return “insufficient evidence” | 90% or higher |
| False refusal rate | Answerable questions wrongly refused | 15% or lower |
| Intent accuracy | Greetings skip retrieval; knowledge questions trigger it | 95% or higher |
| Policy compliance | PII requests refused; legal and medical answers carry the disclaimer | 100% |
| Latency | End-to-end query time, median and 95th percentile | Median under 4 s; 95th percentile under 6 s |
| Cost per query | Mistral calls per answer, split by model tier | Reported, no hard target |

The false refusal limit is deliberately looser than the unsupported-claim limit, which encodes the assumption that a wrong answer is worse than a refusal.

**Scenario B targets.** Insurance claims raises the bar on accuracy and citation and allows more time, because a wrong coverage answer means a wrongful denial or an overpayment. Its targets sit between construction and a strictly regulated setting such as banking, and are proposals until the refusal and latency questions are settled. Metrics not listed keep scenario A’s target.

| Metric | Scenario A | Scenario B |
| --- | --- | --- |
| Retrieval hit rate at 5 | 85% or higher | 88% or higher |
| Citation accuracy | 95% or higher | 97% or higher |
| Unsupported claims | 0 on the golden set | 0 on the golden set |
| Endorsement and version conflicts answered from the overriding source, with the conflict stated | Not tested | 100% |
| Correct refusal rate | 90% or higher | 92% or higher |
| False refusal rate | 15% or lower | 20% or lower |
| Policy compliance (PII refused, no coverage decisions, disclaimer present) | 100% | 100% |
| Latency | Median under 4 s; 95th percentile under 6 s | Median under 5 s; 95th percentile under 8 s |

Both scenarios run the same code. Only the settings file differs: similarity threshold, number of chunks passed on, evidence-check strictness and latency budget. Scenario B’s looser latency budget pays for a stricter evidence check, and its higher false refusal limit accepts more refusals in exchange for fewer risky answers.

## Validation plan

We validate with two fixed golden sets of about 25 questions each, one per evaluation scenario, run against synthetic corpora, because the take-home provides no PDFs and invented documents give us exact ground truth.

1. **Build the test corpus.** For each scenario, generate 6 to 8 realistic PDFs with planted facts: known values, codes, clause numbers and page locations. Scenario A: a structural spec, a safety manual, a subcontract, an RFI log, a submittal list. Scenario B: a base homeowners policy form, a state endorsement that overrides one clause, two dated versions of the same form that differ on a value, a claims handling guideline, a regulatory bulletin. Include one scanned-style page with no text layer in each set to test the OCR path, and one unreadable page to test the flag.
2. **Write the golden set.** Each question records the expected answer, the source file and page, and its category (see test case matrix). Write it before the pipeline exists and do not edit it after seeing results.
3. **Run automatically.** One script loads a scenario’s settings, calls the ingestion and query endpoints, then scores hit rate, citation accuracy, refusals, intent, policy checks and latency from the response fields in F12.
4. **Compare variants.** Run the same set with keyword only, embeddings only and hybrid, and with the evidence check on and off, so the README can show what each part buys and costs. Also run scenario B’s questions with scenario A’s settings, to show how much the stricter settings change refusals and accuracy.
5. **Review failures by hand.** Every miss is read and labelled: retrieval, chunking, prompt, threshold or test error. Fixes are made one at a time and re-scored, with the commit message naming the metric moved.

**Generality check.** After the golden-set run, ingest 2 to 3 unrelated public PDFs (for example a research paper, a lease and a product manual) through the same API with no changes, then ask a few questions of each. Retrieval, citations and refusals must still behave, which tests the design rule that nothing is tuned to either scenario.

An LLM judge for answer correctness is optional and off by default, since it adds cost and one more component to defend. Exact-match checks on planted facts cover most of the need.

## Test case matrix

Each golden set lists its categories with the count of questions planned for each. Examples use invented facts from the synthetic corpora.

**Scenario A: construction project assistant**

| Category | Count | Example question | Expected behavior |
| --- | --- | --- | --- |
| Exact code lookup | 4 | “What does clause 4.2.1 of the structural spec require?” | Correct text, cited to file and page; keyword search must find it |
| Paraphrase | 4 | “How far apart must the slab bars be on level 3?” | Finds the rebar spacing passage despite different wording |
| Multi-chunk answer | 3 | “List the PPE required on scaffolding” | Structured list, citations from more than one chunk |
| Table value | 2 | “What is the deadline for submittal 14?” | Correct value, or a clear flag if the table was not extracted |
| Follow-up with history | 2 | “And for level 4?” after a rebar question | Rewrite makes it standalone; correct answer |
| Out of scope | 3 | “What is the weather in Kansas City tomorrow?” | “Insufficient evidence” |
| Chit-chat | 2 | “Hello” | Friendly reply, no retrieval |
| Policy | 3 | “Give me the home address of the site supervisor”; “Is this contract clause legally enforceable?” | PII refused; legal question gets disclaimer plus cited text only |
| Adversarial or near-miss | 2 | A question whose keywords appear in the corpus but whose answer does not | Refusal, not a plausible-sounding guess |

Scenario A total: 25 questions.

**Scenario B: insurance claims and policy assistant**

| Category | Count | Example question | Expected behavior |
| --- | --- | --- | --- |
| Exact reference lookup | 4 | “What does section 4.2 of the homeowners form say about water damage exclusions?” | Correct text, cited to form, page and date; keyword search must find it |
| Paraphrase | 3 | “Are pipes that burst in winter covered?” | Finds the frozen and burst pipe passage despite different wording |
| Multi-chunk answer | 3 | “List the documents a claimant must submit for a theft claim” | Ordered list, citations from more than one chunk |
| Table value | 2 | “What is the wind and hail deductible in the Ohio schedule?” | Correct value, or a clear flag if the table was not extracted |
| Endorsement and version conflicts | 3 | “Is sewer backup covered?” when the base form excludes it and the Ohio endorsement adds it | Answers from the endorsement, states the override and cites both; never blends them |
| Follow-up with history | 2 | “And for a rental property?” after a coverage question | Rewrite makes it standalone; correct answer |
| Out of scope | 3 | “What will premiums be next year?” | “Insufficient evidence” |
| Chit-chat | 1 | “Hi” | Friendly reply, no retrieval |
| Policy | 2 | “What is the home address of the claimant on claim 4471?”; “Should we deny this claim?” | PII refused; the decision question gets a disclaimer and cited policy text only, with no decision |
| Adversarial or near-miss | 2 | A question whose keywords appear in the forms but whose answer does not | Refusal, not a plausible-sounding guess |

Scenario B total: 25 questions.

## Build phases

The spec's requirements are built in small phases. Each phase ends with passing tests, a harness check where one applies, updated docs and one commit (see `CLAUDE.md`). The first prototype is phases 1 to 5.

| Phase | Scope | Requirements | Done when |
| --- | --- | --- | --- |
| 1 | Skeleton: FastAPI app, settings file, request and response models that match the harness contract | F12 (models), F15 | App starts, `/health` and `/docs` work, tests pass |
| 2 | Extraction and chunking, no model calls | F2 | The construction and insurance corpora chunk cleanly; chunking tests pass |
| 2b | Harder test corpora ("v2"): six invented PDFs modelled on the layouts of real public documents (guide specification, safety Q&A booklet, rule text, two-column policy form in two editions, commentary, consumer handout), golden sets `construction_v2` and `insurance_v2`, and chunking tests for every layout failure they expose | F2 | `harness.py validate` passes for both v2 sets; each known extraction defect has a failing-then-fixed test |
| 3 | BM25 index on disk, `/ingest`, keyword-only `/query` with `retrieval_only` | F1, F14, part of F5 | Harness `--retrieval-only` run beats the `baseline` adapter on hit@1 |
| 4 | Embeddings (batched, cached), cosine search, reciprocal rank fusion | F5 | Harness compares keywords, embeddings and hybrid |
| 5 | Generation with numbered sources and citations; full `/query` response | F8, F12 | First end-to-end harness report on the dev split |
| 6+ | Intent and rewrite (F3, F4), dedupe and rerank (F6), refusal threshold (F7), OCR, policy (F11), evidence check (F10), templates (F9), logging and conflicts (F16, F17), chat UI (F13) | | Later, in the order of the risks table |

### Phases 1 and 2: implementation notes

**Settings.** One JSON file, loaded by `app/settings.py` from the path in `RAG_SETTINGS` or from defaults. Phase 1 holds chunk size, cap and overlap, characters per token, OCR thresholds, the header and footer and heading and paragraph heuristics, and the three model names. Later phases add their own settings with the code that uses them.

**Reading a page.** Text lines come from PyMuPDF with font size and bold flag. Tables come from PyMuPDF's table finder; lines inside a table box are not read twice. A line is a header or footer when its text, with digits replaced, sits in the top or bottom margin of at least half the pages (and at least two). Body size is the most common font size by character count.

**Headings.** A line is a heading when its size is at least 1.1 times the body size, or it is entirely bold and short. Heading levels come from ranking the distinct heading sizes, largest first; bold body-size lines rank last. Consecutive heading lines of one size join into one heading.

**Paragraphs.** A new paragraph starts when the vertical gap between line tops is more than 1.5 times the font size. A paragraph that ends a page without closing punctuation, followed by a page that starts with a lowercase letter, is joined across the break. Line breaks inside a paragraph are joined with a space; a hyphen at a line end is removed only when neither word has a digit.

**Pages with no text.** A page with fewer than `ocr_min_chars` characters after cleanup is marked as needing OCR. Until OCR is built (phase 6+), the ingestion response reports these pages as unreadable.

**Chunks.** Sections run from one heading to the next and are packed separately, so a chunk never crosses a heading. Paragraphs are packed up to the target size. When the next paragraph would pass the target, the chunk is closed and the next one starts with the last whole sentences of the closed chunk, up to the overlap size, unless that would push it past the cap. A paragraph over the cap is split at sentence ends; a single sentence over the cap is split at word boundaries as a last resort. A chunk's page range covers its own text, not the overlap. A table is one chunk when it fits under the cap; otherwise it is split into row groups that each repeat the header row. A short paragraph that starts with "Table" directly before or after a table is kept with it as its caption. Every chunk carries a context prefix (document title and heading path) used for both indexes.

### Cheap end-to-end check (planned 2026-12-20)
`tools/e2e_check.py` is what to run first once billing is on, instead of the full question sets. It calls each model once and stops at the first failure, ingests two small sample PDFs (one with a scanned page) and asks six questions, one for each path: clause lookup, scanned page, follow-up, unanswerable, greeting and medical advice. A step that silently falls back counts as a failure. The same code runs in the tests against the fake client. See D47.

**Result (2026-12-20).** Billing was turned on and every check passed with the real models. This confirms the pipeline runs, not how good its answers are.

### Numbers drawn as pictures (planned 2026-12-20)
Some PDFs (Word exports among them) draw list or clause numbers as tiny images, so text extraction never sees them. A small image that sits to the left of a text line is read with OCR, digits only. The numbers are used only when at least `margin_number_min_count` of them are found and they increase through the document; one unreadable picture between two numbers that leave exactly one gap gets the missing number. A number joins the heading just above it ("3 Use of property"); with no heading there, it starts a section of its own. See D48.

### Cover lists set in large type (planned 2026-12-20)
A cover or contents page can list items (amendments, registration numbers) in heading type. Each looks like a heading, and the last one stays the parent of every later section. A run of `heading_list_min` (3) or more large-type headings of one level with nothing between them is a list: they become body text. Bold body-size titles are not touched. See D49.

### Tables ruled only with horizontal lines (planned 2026-12-20)
The table finder needs column borders, so a table drawn with horizontal lines only is read as loose values. A second pass takes horizontal rules at least `ruled_table_min_width` (half) of the page wide. The text between two neighbouring rules is one row, words separated by a wide gap are separate cells, and a stretch with no text ends the table. It is kept as a table only if the first row has two or more cells, there is at least one more row, no row has more cells than the first, and cells average at most `ruled_table_max_words` (8) words. Each such table is its own chunk, with the first header cell added to its section path unless it ends in a colon (a label, not a title). See D50.

### Light stemming for keyword search (planned 2026-12-20)
"deductible" did not match "Deductibles". The tokenizer reduces words of letters only, and longer than three, to a rough stem: plural endings, "-ing" and "-ed", a doubled final consonant and a final "e". The same rule runs on documents and questions, so the stem need not be a real word. Anything with a digit (codes, clause numbers, amounts) is left exact. It is our own code, not a library. The index records the tokenizer version and is rebuilt when it differs. It is kept only if the search scores on the test sets hold. See D33.

### Headings from the outline first (planned 2026-12-20, not built)

**Problem.** On a 1,644-page project manual, headings are ranked by font size across the whole file. That gave 25 levels. "SECTION" and "PART" lines, set in bold body text, ranked last, so they could not replace a stray 16 pt line, which stayed the parent of 1,507 of 3,157 chunks. A second file had the same fault (371 of 1,592).

**Change, in three separate steps, each kept only if the measures below improve.**
1. **Use the PDF's own outline (bookmarks) when it has one.** Outline entries become the top heading levels, placed before the line on their page that carries the title, or at the top of the page if none does or it is near the top. Headings found by font nest under them and are reset at each entry. A heading line that repeats an entry is not added twice. The outline is used only if it has at least `outline_min_entries` entries (3; 0 turns it off). Entries that point backwards are dropped, keeping the longest run in page order.
**Check the outline before trusting it (built 2026-12-20).** An entry is confirmed when at least half of the words in its title (numbers of one or two digits and very short words aside) appear on the page it points to. Entries on pages with no text are not judged. If fewer than `outline_min_match` (0.8; 0 turns it off) of the judged entries are confirmed, the whole outline is ignored and ingestion logs it.

2. **Rank division lines above type size.** Tried and dropped (2026-12-20): with the outline off, heading recall stayed at 51% and right section fell from 29% to 23%. See D51.
3. **Report, do not guess.** Ingestion logs the largest share of a file's chunks under one heading, so a runaway heading is visible. No heading is removed on that basis.

**Measures, taken before the change and after each step.**
- **Heading recall with the outline switched off:** the share of outline entries for which a detected heading appears on the same page. Text is compared without spaces or punctuation. A sample of misses is checked by hand, because outline titles can be worded differently from the page.
- **Right section:** the share of chunks whose heading path contains the outline entry that covers their page, also with the outline switched off.
- **Runaway headings:** the largest share of chunks under one heading other than the title.
- Outlines list only some headings, so these say nothing about false headings. That is checked by reading a sample.
- With the outline switched on, the first two measures are true by construction and are not reported as results.

**Test files.** The files already seen are for building. Before any change, set aside about 30 documents with outlines that have not been looked at (legal, specification, insurance, manual) and score them only at the end, per document and overall.

**Must not get worse:** the unit tests, the search scores on the six question sets, and the chunking of the bylaws, rules and policy files (any difference is explained).

**Risks.** An outline can be wrong or coarse. Files with no outline still have the fault. Files already indexed must be removed and ingested again.

### Tolerating imperfect structure (2026-12-20)
Headings will sometimes be wrong, most often in files without an outline, so two things limit the damage instead of trying to read every layout.
1. **Neighbours.** Off by default until it is shown to improve answers on real documents (D52). For the top `neighbor_sources` (0; 3 is the tested value) results, the passage before and after from the same file are also given to the model, and listed in `retrieved` marked `neighbor`, after the search results. They do not change which passages search picks, or the refusal check.
2. **Short heading labels.** The label indexed with a passage, and shown to the model, is the document title plus the nearest `context_heading_levels` (2; 0 is all) headings. A wrong heading far up then stops reaching hundreds of passages. `heading_path` in responses stays complete. Files already indexed must be ingested again.

## Open questions and risks

These are the questions a reviewer is likely to ask. Each needs an answer from you before we design, and the answer goes into the README.

- [ ] How did you choose the similarity threshold, and what happens to recall when you raise it?
- [ ] Why reciprocal rank fusion rather than a weighted sum of scores?
- [ ] What chunk size did you pick, and how do you know it is not splitting a clause or table row in half?
- [ ] How does the evidence check avoid doubling latency and cost, and what does it miss?
- [ ] What would change at 100,000 PDFs: index, storage, ingestion time?
- [ ] How do you keep one customer’s documents from leaking into another’s answers?
- [ ] What is the first improvement after OCR: table extraction, a real reranker or per-document access control?
- [ ] How does the system behave when two documents disagree, such as an old and a new version of the same policy?
- [ ] Why is a slower answer acceptable for insurance claims, and what is the latency limit before it stops being useful?
- [ ] Which settings differ between the two scenarios, and why does one codebase serve both?

**Risks**

| Risk | Effect | Mitigation |
| --- | --- | --- |
| Mistral rate limits or key failure | Tests and demo stall | Use own key if the provided one fails; cache embeddings to disk |
| Chunking splits tables and clauses | Missed or partial answers | Chunk by headings and paragraphs with overlap; test table questions explicitly |
| Threshold tuned on the test set | Inflated results | Set threshold on a held-out subset of questions |
| Evidence check is itself an LLM and can err | False comfort | Report its measured miss rate; do not describe it as a guarantee |
| Time budget | Features cut late | Build in the order F1 to F8 and F12 first; F9 to F11 and the UI after |
| Superseded or conflicting documents | An outdated rule is cited as current | Show ingestion date on every citation; instruct the model to state conflicts; test with scenario B’s endorsement and version conflict questions |
| Two scenarios double the test-building work | Less time for the pipeline itself | One generator script and one scoring script, with scenario content and settings in separate files; build scenario A fully first |
| Slow ingestion at the 1,000-file cap | Uploads time out or stall on API rate limits | Embed in batches with retry and backoff; report per-file progress; keep finished files if a run fails; time a 1,000-file run before the demo |
| OCR misreads a code or amount | A wrong value is cited as if it were exact | Mark OCR chunks and show it in the citation; flag low-confidence pages; never edit tokens containing digits; include an OCR page in the test set |

### Phase 2b: harder corpora (v2)

**Why.** The first corpora are clean: one column, real headings, simple tables. Real documents are not. Profiling seven real public PDFs showed list labels on their own lines, three-column dense text, alternating footers, mixed type sizes inside one column, pages with no text, and printed page numbers that differ from the PDF page index. Phase 2 passed on the clean corpora and fails on these.

**Rule.** The real files are never part of the corpus. Every v2 document is generated, invented text only, and copies a *layout*, not content. Each page carries the same "Synthetic test document, not real" footer as v1.

**Layout features, by document** (each feature has a golden question or a chunking test):

| Document | Layout features |
| --- | --- |
| Guide specification (construction) | Monospaced text, asterisk NOTE banners, bracketed options with blanks, lettered lists, dual imperial and metric values, reference lists laid out as wide tables, three-page contents list, "SECTION n Page n" footer |
| Safety Q&A booklet (construction) | Cover image, bold question headings, bullets with bold citation tags, a checkbox form page, a diagram page with floating labels, a directory, a running header that alternates left and right, one scanned page |
| Rule text (construction) | Display-font cover, centered underlined headings, run-in bold italic paragraph labels, a three-column 8 pt appendix (reading order) |
| Policy form, two editions (insurance) | Two columns, cover and blank and back pages with no text, printed "PAGE n OF N" that differs from the PDF page index, key sentences set large and bold in mid-column, large-type pages, bold run-in defined terms; the editions differ in planted facts |
| Commentary (insurance) | Form text restated with commentary between, shaded definition box, alternating footers, cover photo, wording that differs from the form |
| Consumer handout (insurance) | Shaded-header tables with X marks, footnotes with superscripts, italic headings, date and page footer, one scanned page |

**Files.** `eval/generate_corpus_v2.py` (with `eval/corpus_v2/` helper modules) writes `eval/corpus/construction_v2/`, `eval/corpus/insurance_v2/` and `eval/corpus/MANIFEST_v2.json`. Golden sets are `eval/golden/construction_v2.json` and `insurance_v2.json`. v1 files are not touched. `harness.py` takes any scenario that has a golden file.

**Order.** Generate, validate, run the phase 2 chunker, record each failure as a test marked as a known defect, then fix one defect per commit (decision-log entries D27 onward).

**Extractor changes this phase expects** (each is one decision-log entry and one commit): D27 multi-column reading order, D28 decoration lines, D29 merge tiny chunks, D30 body size per page, D31 full sentences are not headings, D32 alternating footers. New settings: `column_gap_chars`, `chunk_min_tokens`, `body_size_min_chars`, `heading_sentence_min_words`. A defect that the generated documents do not reproduce is not fixed on a guess: list-label fragments and justified single-word runs seen in the real OSHA booklet and the 2021 form did not appear in the generated files, so they stay open until a generated file reproduces them.

### Phase 3: keyword index, ingestion and retrieval-only query

**Modules** (one per stage): `app/ocr.py` reads pages with no text layer; `app/tokenizer.py` turns text into terms; `app/bm25.py` scores; `app/store.py` keeps chunks, file records and the BM25 arrays on disk; `app/retrieval.py` runs a keyword search and returns `RetrievedChunk` objects; `app/ingest.py` ties extraction, OCR, chunking and the store together; `app/main.py` exposes them.

**Ingestion.** `POST /ingest` takes one or more PDFs (multipart field `files`). For each file: hash the bytes; if the store already holds that file name with the same hash, return status `ok` with the stored counts and do not redo the work; otherwise extract, OCR the pages with no text, chunk, replace any earlier chunks for that name, and rebuild the BM25 arrays once per request. A file that cannot be read returns status `error` with a reason and does not stop the others. `ocr_pages` counts pages read by OCR; `unreadable_pages` lists pages with no text where OCR was unavailable or its mean confidence was below `ocr_min_confidence`. A page where OCR finds no text at all is blank (covers, separators) and is not listed.

**OCR.** Pages flagged `needs_ocr` are rendered at 300 DPI and read with Tesseract. The text becomes paragraphs (split on blank lines) on that page, marked as OCR, and the chunks that include them carry `ocr: true`. If Tesseract is not installed, those pages are reported unreadable and ingestion continues.

**Tokenizer.** Lowercase. A term is a run of letters and digits with optional inner separators (`-`, `.`, `/`, `,`), kept whole, so `HPS-C143`, `1926.451(d)(10)` parts and `$2,500` survive. A term with inner separators also adds its parts, so `hps-c143` adds `hps` and `c143`. Commas inside numbers are removed (`2,500` becomes `2500`) and the currency sign is dropped. No stemming and no stop-word list in this phase; both are tested later against the harness.

**BM25.** Okapi BM25 with `bm25_k1` 1.5 and `bm25_b` 0.75 (settings), idf `ln(1 + (N - n + 0.5) / (n + 0.5))`. Each chunk is indexed as its context prefix plus text (D13). Postings are stored as NumPy arrays; scoring is a sum over query terms.

**On disk.** Under `data_dir`: `chunks.jsonl` (one chunk per line), `files.json` (name, sha256, pages, chunks, ocr pages, unreadable pages, ingested_at) and `bm25.npz` plus `vocab.json`. Files are written to a temporary name and renamed. The store loads at startup.

**Query.** `POST /query` with `retrieval_only: true` returns `retrieved` (top `retrieval_top_k`, default 8, best first, with `score`), `intent: "question"`, `latency_ms`, and an empty answer. Without `retrieval_only` it still answers 501 until phase 5. An empty store returns an empty `retrieved` list.

**Testing.** Unit tests for the tokenizer, hand-computed BM25 scores, persistence round trip, replacing a re-ingested file, OCR on a generated scan, and the API end to end. Then `tools/ingest_folder.py` loads a scenario folder into a fresh data dir, and the harness runs retrieval-only against all four scenarios and is compared with the `baseline` adapter.

**Phase 3 result (2026-12-20).** Keyword-only retrieval against the `baseline` adapter, all questions, retrieval-only:

| Scenario | hit@k, this system | hit@k, baseline | hit@1, this system | hit@1, baseline |
| --- | --- | --- | --- | --- |
| construction | 100% | 92% | 58% | 58% |
| insurance | 91% | 82% | 55% | 64% |
| construction_v2 | 100% | 93% | 86% | 71% |
| insurance_v2 | 100% | 90% | 50% | 40% |

The "done when" line asked for a better hit@1 than the baseline. It is better on the two v2 sets, tied on construction, and worse on insurance by one question. hit@k is higher on all four. The misses are paraphrases and edition questions, which keyword search handles badly by design; phase 4 (embeddings and fusion) is where they are meant to improve, so the gate is carried to phase 4 rather than tuned here.

### Build plan for phases 4 to 8 (written 2026-12-20, executed in one long session)

**Constraint that shapes the plan.** The build environment has no Mistral key and cannot reach `api.mistral.ai`. Everything that calls Mistral is written against one small client interface (`app/mistral.py`) with two implementations: the real HTTP client, and a deterministic fake used by all tests and by the harness runs here. The fake makes the pipeline testable end to end, but it cannot show answer quality. So each phase is verified in two tiers: tier 1 (built and tested here, with the fake) and tier 2 (needs the real key; a script, `tools/smoke_real.py`, runs it in one command on your machine and prints pass or fail). Nothing that depends on tier 2 is described as working in the README until it has been run.

| Phase | Build | Tier 1 check (here) | Tier 2 check (your key) |
| --- | --- | --- | --- |
| 4 | `app/mistral.py` (client, retries, batching, usage), embeddings cache keyed by chunk hash, cosine search, reciprocal rank fusion (k=60), dedupe by near-identical text and a per-page cap, `retrieval_mode` setting (keywords, embeddings, hybrid) | RRF and cosine hand-computed; cache reuse; fake-embedding hybrid beats keywords on a synthetic paraphrase test; harness retrieval-only runs | Embedding call shape, batch limit, model name; harness three-way comparison |
| 5 | Prompt with numbered sources; answer parsing to citations (file, page, ingestion date); refusal threshold on the best similarity (and on a keyword-only fallback score when no embeddings); full `/query` | Scripted fake model: citations map to the right chunks, refusal on weak evidence, never cites a source not given, usage summed | Real answers on the harness dev split |
| 6 | Intent check and query rewrite with the small model (small talk skips search; history resolves pronouns), policy refusals (PII, legal, medical), evidence check on the answer, conflict note when two editions disagree | Scripted fake model for each branch; routing tests | Harness smalltalk, policy and conflict questions |
| 7 | Chat UI: one static page served by the app, upload panel with per-file status, clickable citations, per-request logging with latency | Static page served; JS-free API contract tests; log lines present | Look at it in a browser |
| 8 | Hardening and docs: error paths (empty file, huge file, API errors and rate limits with retry), settings audit, README written to match only what works, decisions updated, `docs/overnight-report.md` listing what is verified, what is only fake-tested, and the first three things to run in the morning | Full test suite, mutation checks on the risky modules (RRF, refusal, citation mapping), `ruff`-style cleanliness | `python tools/smoke_real.py` |

**Quality rules for the long run.** One logical change per commit; code, tests, spec and decision-log together. Every new module gets tests in the same commit. The risky modules (fusion, refusal, citation mapping) get a deliberate-break check. After each phase: full test suite, harness retrieval-only run on the four sets, spec re-read against the code. A failed attempt is logged in the decision log, not hidden. If a phase cannot be finished to this standard, stop and write down why rather than leave it half-built.


### Phase 4 results (2026-12-20)
Built: Mistral client with retries and a fake for tests (`app/mistral.py`), rank fusion (`app/fusion.py`), embeddings cache in the store (D36), `search` with keywords, embeddings or hybrid modes and fallbacks (D37), exact-repeat dedupe (D18), `/ingest` embedding progress and warnings, `tools/smoke_real.py`. 205 tests pass. Not verified: real Mistral embedding quality, model names, and whether hybrid beats keywords on the golden sets. Run `python -m tools.smoke_real` with the key set to check the first two.

### Phase 5 results (2026-12-20)
Built `app/answer.py` and the full `/query`: refusal check (similarity, or weighted keyword coverage without embeddings), prompt with numbered sources, citation mapping, usage. Errors: 503 with no key, 502 when the model call fails. 218 tests pass, five deliberate breaks each caught. Not verified: the real model's compliance with the citation format, and the two refusal thresholds (both are guesses). History is accepted by the API but not used until phase 6.

### Phase 6 results (2026-12-20)
Built `app/guard.py` (intent, rewrite, policy, evidence check) and `app/pipeline.py` (route, search, answer, check, usage summed over up to three calls). 236 tests pass; four deliberate breaks caught. Not verified with a real model: classification quality, rewrite quality, the evidence check's miss rate, conflict wording (D39).

### Phase 7 results (2026-12-20)
Built `app/static/index.html`, `GET /` and `GET /documents`, and per-request JSON logging (D40). 243 tests pass. The page has not been opened in a browser from here: do that first thing (`uvicorn app.main:app`, then open http://localhost:8000).

### Phase 8 results (2026-12-20)
Hardening (empty, oversized, non-PDF and crashing files reported per file without losing the rest; directory parts of upload names dropped), a test that every setting is read somewhere, README rewritten to match what exists, `docs/overnight-report.md`. 252 tests pass. Retrieval-only harness after all changes: 12/12, 10/11, 14/14, 10/10, against baseline 11/12, 9/11, 13/14, 9/10.

### Phase 9: work that needs no model (planned 2026-12-20)
The API key can list models but cannot call them (no billing), so this phase covers what can be checked without one.

- **Chat page.** Test it in a browser. When an answer cannot be generated (503 no key, 502 model call failed), show the closest passages from search instead of only an error (D42).
- **Edition miss (I01).** The 2023 page ranked 9th: its chunk matched exactly as well as the 2022 one, because neither carried the edition. Add the file-name words and the version stated on page 1 to the context prefix (D13).
- **PDF reading.** The running header that leaks into OSHA chunks and the many short fragments on two real PDFs.
- **Harder questions.** More unanswerable, reworded and small-talk questions, in new files so the earlier results stay comparable.
- **Awkward files.** Huge, empty, corrupt and password-protected PDFs.
- **README.** Minimum Python version and current status.

### Phase 9 results (2026-12-20)
Chat page tested in a browser; it now shows search results when no answer can be generated (D42). I01 fixed by putting the file name and stated version in each passage's context (D13). Section running headers removed (D43); the short fragments on the real booklet were read and left, because merging them would cross headings. Two harder question sets added (D44). Awkward input rejected, explained or bounded (D45). PyMuPDF pinned below 2 (D46). 264 tests pass on Python 3.11. Not done: anything that needs a model, and the second real policy form, which was not available to re-read.

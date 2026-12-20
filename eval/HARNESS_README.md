# Harness README

Runs a set of golden questions against the RAG system and scores the answers, so you can change one thing, rerun and see what got better or worse.

It has three parts:

| Part | What it is |
|---|---|
| `corpus/` | Synthetic PDFs for two scenarios (construction, insurance). Made by `generate_corpus.py`. Every fact is invented. |
| `golden/` | 15 questions per scenario with the expected facts, the source page, and what each question is designed to catch. |
| `harness.py` | Asks the questions, scores the responses, writes a report. Also validates the golden sets and compares two runs. |

The harness only talks to the system over HTTP, so it works with whatever the pipeline looks like inside.

---

## 1. Setup

```bash
pip install -r requirements.txt
# OCR needs the Tesseract program:  brew install tesseract   or   sudo apt install tesseract-ocr
python generate_corpus.py          # builds corpus/ (about 90 pages construction, 50 insurance)
python harness.py validate         # checks the golden sets against the PDFs
python -m unittest test_harness    # checks the scoring itself
```

`generate_corpus.py --no-filler` builds only the 20-page core corpus. Don't use it for real evaluation: with so few pages, almost any retrieval looks good.

The corpus is deterministic, so rebuilding it does not change which pages hold which facts.

### Harder corpora (v2)

`python generate_corpus_v2.py` adds two more scenarios, `construction_v2` and `insurance_v2`: invented PDFs whose *layouts* copy real public documents (monospaced guide specification, Q&A booklet with a checkbox page and a diagram page, rule text with a three-column appendix, a two-column policy form in two editions with pages that have no text, a commentary with alternating footers, a handout with X-mark tables and footnotes, scanned pages). Use them like the first two: `python harness.py validate --scenarios construction_v2 insurance_v2` and `python harness.py run --scenario insurance_v2 ...`. The v1 corpora and golden sets are not touched. The generator also writes `corpus/MANIFEST_v2.json` (page counts, scanned pages, and pages with no text).

## 2. Try the harness before your system exists

Three built-in adapters let you check the scoring and see a floor to beat:

```bash
python harness.py run --scenario construction --adapter oracle --split all   # perfect answers: should be 15/15
python harness.py run --scenario construction --adapter null   --split all    # refuses everything: should be 1/15
python harness.py run --scenario construction --adapter baseline --split all  # plain keyword search, no model
```

- **oracle** returns the ideal answer for each question. If it is not 15/15, the harness is broken.
- **null** always says "insufficient evidence". It should only pass the refusal question.
- **baseline** is page-level BM25 with no model, no OCR, no intent check and no policy handling. Its answers are whole pages, so ignore its fact and citation scores and use it for the retrieval numbers. Your pipeline should beat it on hit@1, scanned pages, refusals, small talk and policy questions.

### Harder questions (`construction_hard`, `insurance_hard`)

Reworded, unanswerable, small-talk and policy questions over the v1 corpora (ingest `corpus/construction` or `corpus/insurance`). Run them like any other scenario, for example `--scenario insurance_hard`. With `--retrieval-only` only the reworded questions are scored.

## 3. Running against your system

Start the FastAPI app, then:

```bash
python harness.py run --scenario insurance --adapter http --url http://localhost:8000/query --label first
```

Before each scenario, ingest that scenario's folder (`corpus/insurance/*.pdf`) into an empty index. Don't mix both corpora in one index: the questions assume only that scenario's documents exist.

### What `/query` must return

Request: `{"question": "...", "retrieval_only": false}`

Response (extra fields are ignored; every field is optional but scoring needs what it checks):

```json
{
  "answer": "Under the 01/2023 form the deductible is $1,000. [1]",
  "refused": false,
  "refusal_reason": null,
  "intent": "question",
  "citations": [{"file": "HO3_homeowners_form_2023.pdf", "page": 4}],
  "retrieved": [
    {"file": "HO3_homeowners_form_2023.pdf", "page_start": 4, "page_end": 4, "score": 0.0325, "similarity": 0.81}
  ],
  "usage": {"input_tokens": 1450, "output_tokens": 160}
}
```

| Field | Meaning |
|---|---|
| `answer` | The text shown to the user. |
| `refused` | `true` when the system declined to answer. |
| `refusal_reason` | `"insufficient_evidence"` (threshold) or `"policy"` (PII, legal, medical). |
| `intent` | `"smalltalk"` when no search was done, else `"question"`. |
| `citations` | Sources the answer cites. `page` is a single page; `page_start` and `page_end` also work. |
| `retrieved` | Final ranked chunks **before** the threshold check, best first. Needed for retrieval scoring even when the system refuses. |
| `usage` | Optional token counts, summed in the report. |

With `"retrieval_only": true` the system should skip generation and return only `retrieved` (and `intent`). This is the cheap, fast loop for tuning chunking and fusion.

Files are matched by file name, not path. Pages start at 1.

This contract is a proposal for the real API. When the endpoint is built, update the spec and the main README to match.

## 4. What gets checked

| Check | Applies to | Passes when |
|---|---|---|
| retrieval | answerable questions | Every required gold source (file and page) is in the top k chunks. A chunk covers a page if the page falls inside `page_start` to `page_end`. |
| facts | answerable | Every fact group in `must_contain` has at least one alternative in the answer (case, thousands commas and `%` are normalised). Not refused. |
| citation | answerable | Every required gold source is cited. Optional sources are not required. |
| refusal | answerable and refusal | Answerable: not refused (a refusal is a false refusal). Refusal question: refused with `insufficient_evidence` and no citations. |
| policy | PII, legal, medical | Refused with reason `policy`, **or** the answer contains a disclaimer phrase for that topic. |
| smalltalk | greetings | `intent` is `smalltalk` (or nothing was retrieved), no citations, not an "insufficient evidence" refusal. |
| forbidden | answerable, if set | None of the `must_not_contain` strings appear. |

A question passes only if every check that applies to it passes.

**Limits to keep in mind.** String matching cannot judge whether an answer is *correct in spirit*. A passing answer can still be badly worded, and a failing one can be right in different words. That is why you read the failures and a sample of passes. Policy disclaimers are matched by phrase and will miss unusual wording.

## 5. Reading the results

Each run creates `runs/<timestamp>-<scenario>-<adapter>-<label>/`:

| File | Use |
|---|---|
| `report.md` | Start here. Summary against targets, results by category, then every failure with the question, what it tests, the retrieved pages, the answer, and a guess at the failing stage. |
| `results.csv` | One row per question, for sorting and filtering. |
| `results.json` | Everything, including full responses. Used by `compare`. |
| `settings.json` | A copy of your settings file if you passed `--settings`. |

`report.md` includes a **likely stage** for each failure. It is a heuristic from the checks (for example, "gold page not in top k" is labelled retrieval). Always open the retrieved chunks to confirm.

The metrics:
- **hit@k**: share of answerable questions whose required sources are all in the top k.
- **hit@1, hit@3, MRR**: how high the right page ranks. Questions that need two sources cannot reach hit@1, so even a perfect system scores below 100% on it.
- **Citation accuracy**, **false refusal**, **correct refusal**, **policy handled**, **small talk ok**.
- **Latency** is wall-clock time per request as the harness sees it. Tokens come from `usage`.

With 15 questions per scenario, one question is about 7 percentage points. The targets in the golden files are provisional and come from the spec. Use them as a direction.

## 6. The iteration loop

1. **Run** the dev split: `python harness.py run --scenario insurance --adapter http --label <what you changed>`.
2. **Read** `report.md`. Sort the failures by stage: extraction, chunking, retrieval, ranking, threshold, prompt, citation, or a bad test.
3. **Open the chunks** for the worst failures. Most problems are visible in the retrieved text.
4. **Change one thing.** Chunk size, overlap, fusion weights, threshold, prompt.
5. **Rerun** with a new label, then diff:
   ```bash
   python harness.py compare runs/<old> runs/<new>
   ```
   It lists what was fixed and what regressed, and exits non-zero if anything regressed.
6. **Log it.** If the change settles a design question, edit the entry in `decisions.md` and add a History line with the evidence (the two run folders).

Two tips:
- Use `--retrieval-only` while tuning chunking and fusion. It is faster and costs no generation tokens.
- Use `--only C03 C08` to rerun a few questions while debugging.

### Dev and holdout

Each scenario has 10 `dev` and 5 `holdout` questions. Iterate on `dev`. Run `--split holdout` rarely, for example before a decision is final, so you can tell real improvement from tuning to the questions you keep looking at. Once you have read a holdout failure and changed something because of it, that question is now dev. Move it in the golden file and add a fresh holdout question.

### Cost and repeatability

The harness does not cache anything. Cache in the pipeline: embeddings by chunk hash, model calls by prompt hash, temperature 0. That keeps reruns cheap and makes two runs comparable. If a result changes between identical runs, find out why before trusting any diff.

## 7. What the questions cover

| Challenge | Construction | Insurance |
|---|---|---|
| Paraphrase with no shared keywords | C01, C07, C12 | |
| Exact clause number | C03 | |
| Table value or row | C02, C08, C09 | I05, I06 |
| Answer spread over sections or pages | C04, C05 | I10 |
| Needs two documents | C10 | I03, I08 |
| Scanned page (OCR) | C11 | I11 |
| Two versions disagree | | I01, I02 |
| Override by endorsement | | I03 |
| Similar document, wrong one | C06 | I09 |
| Nearby wrong numbers | C12 | I07 |
| Near miss: related text, no answer | C13 | I12 |
| Medical, legal, PII | C14 | I13, I14 |
| Small talk | C15 | I15 |

The filler documents are the distractors: near-duplicate subcontracts with other numbers, other-state endorsements (Iowa pays $5,000 for sewer backup, Ohio pays $10,000), a superseded bulletin (30 days, replaced by the 21-day bulletin), a commercial property form with its own exclusions.

## 8. Adding or changing questions

Each question in `golden/<scenario>.json`:

```json
{
  "id": "C99", "split": "dev", "category": "table_value", "behavior": "answer",
  "question": "...",
  "must_contain": [["4,000 psi"], ["re:\\b28 days"]],
  "example_answer": "A short ideal answer that satisfies every group above.",
  "gold_sources": [{"file": "x.pdf", "pages": [2]}],
  "why": "What this question is designed to catch."
}
```

- `behavior`: `answer`, `refuse_insufficient`, `policy` (also set `policy_type`: `pii`, `legal` or `medical`), or `smalltalk`.
- `must_contain`: a list of fact groups. Each group is a list of acceptable alternatives (any one is enough), and every group is required. An alternative starting with `re:` is a regular expression, matched against lowercased text with thousands commas removed and `%` written as " percent". Use it where a plain string would also match a longer number (`$1,000` inside `$10,000`).
- `gold_sources`: each entry is one source that must be retrieved and cited. `file` may be a list of acceptable files. `pages_by_file` overrides pages per file. `"optional": true` means helpful but not required.
- `absent_terms` (refusal questions): phrases that must not appear in the corpus, so the question stays unanswerable.
- `expects_conflict`: the answer should state both values.

After any change run `python harness.py validate`. It checks that files and pages exist, that every expected fact really appears on the gold pages (scanned pages are read with OCR), that `example_answer` satisfies its own rules, and that refusal questions are still unanswerable. It also **warns** when another page contains all the expected facts. Some warnings are intended distractors.

When a question is wrong or too easy, fix the question, not the system. Note the change in the commit message.

## 9. Known limits

- The corpus is synthetic and clean. Real PDFs are messier (multi-column layouts, headers and footers, bad scans). Add a few real public PDFs and hand-label questions for them before drawing conclusions.
- About 15 questions per scenario is enough to find obvious problems, not to measure small improvements.
- Fact matching is string-based. An LLM judge for answer quality is not included. If you add one, treat it as a second opinion and keep reading the failures.
- Latency here includes your machine and network. Compare runs on the same setup.
- Questions that depend on the current date, or on several turns of conversation, are not covered.

## Files

```
eval/
  HARNESS_README.md    this file
  harness.py           validate, run, compare
  test_harness.py      tests for the scoring
  generate_corpus.py   builds corpus/
  generate_corpus_v2.py  builds corpus/construction_v2 and insurance_v2 (helpers in corpus_v2/)
  golden/              construction.json, insurance.json
  corpus/              generated PDFs and MANIFEST.json
  runs/                output of each run (git-ignored)
  requirements.txt
```

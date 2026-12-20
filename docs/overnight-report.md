# Overnight build report (2026-12-20)

> **Later on 2026-12-20:** billing was turned on and `tools/e2e_check.py` passed with the real models. Statements below that no model has run are out of date; quality is still unmeasured.

*Later work is in the spec (phase 9) and the decision log; some statements below are out of date.*

Phases 4 to 8 of the plan are built, tested and committed (one commit per phase, local only: nothing has been pushed). The full test suite has 252 tests and passes.

## What was verified, and how

| Area | Verified here | How |
| --- | --- | --- |
| PDF reading, chunking, OCR, keyword index, `/ingest` | Yes, on generated PDFs | Tests, and the harness retrieval-only run on four sets after the final change: 12/12, 10/11, 14/14 and 10/10 against a baseline of 11/12, 9/11, 13/14 and 9/10 |
| Mistral HTTP client (batching, retries, backoff, 401, short replies) | Yes, against a scripted transport | `tests/test_fusion_client.py` |
| Embedding cache, rank fusion, hybrid search and its fallbacks | Yes, against a fake embedder | `tests/test_retrieval.py`; a broken fusion formula fails 7 tests |
| Refusal threshold, prompt, citation mapping | Yes, against a scripted model | `tests/test_answer.py`; five deliberate breaks each fail a test |
| Intent, rewrite, policy, evidence check, usage totals | Yes, against a scripted model | `tests/test_pipeline.py`; four deliberate breaks each fail a test |
| Upload errors, size limit, restart, odd input, unused settings | Yes | `tests/test_hardening.py` |
| Chat page | Partly | Served, every element the script uses exists, only real endpoints called, no HTML injection, script parses in Node. **Never opened in a browser.** |

## What is NOT verified

- Anything that depends on the real Mistral API: the model names (`mistral-embed`, `mistral-small-latest`, `mistral-large-latest`), the embedding request shape, JSON mode, whether the large model follows the `[n]` citation format and the `INSUFFICIENT_EVIDENCE` marker, and the quality of answers, intent labels, rewrites and the evidence check.
- Whether hybrid search beats keyword search. The fake embedder is a hashed bag of words, so any harness run with it says nothing about real embeddings.
- The two refusal thresholds (`refuse_similarity` 0.5, `refuse_keyword_coverage` 0.5). They are guesses.
- Conflicting editions (D39): handled by the prompt only.
- Real-file extractor items still open from phase 2b: a running header that leaks into some OSHA chunks, and many short fragment chunks on two real PDFs.

## First three things to run in the morning

1. `export MISTRAL_API_KEY=...` then `python -m tools.smoke_real`. It checks the three model names, embeddings, JSON mode and a small end-to-end search, and prints PASS or FAIL for each. Fix names in `settings/default.json` if any fail.
2. `uvicorn app.main:app`, open http://localhost:8000, drop in `eval/corpus/insurance_v2`, and ask a few questions. Click a citation. This is the first time the page and the real model meet.
3. Run the harness with real answers on each scenario (`cd eval && python harness.py run --scenario insurance_v2 --adapter http --url http://localhost:8000/query --split all`), read `report.md`, then tune the two refusal thresholds from the failures.

## Changes worth knowing about

- `/query` without `retrieval_only` now answers (503 with no key, 502 if the model call fails). It makes up to three model calls: intent and rewrite (small model), answer (large model), evidence check (small model). `intent_check` and `evidence_check` settings turn the first and last off.
- Dedupe was narrowed (D18): only exact repeats within a file are dropped, so two editions that differ by one number both reach the model.
- New settings: retrieval mode, candidate pool, rank-fusion constant, Mistral client limits, refusal thresholds, answer sources, history turns, intent and evidence switches, upload size limit. A test fails if a setting exists that nothing reads.
- New dependencies in `requirements.txt`: httpx (it was only in the dev file), pillow, pytesseract. `reportlab` is dev only.
- Decisions D36 to D40 added; D16 to D22 updated with what was built and tested.

## Known weak spots

- OCR and embedding run inside the upload request, so a large upload blocks the server until done. Fine for a prototype, not for many users.
- The log lines contain question text.
- No streaming: the page shows the answer when it is complete.
- Nothing pushed to GitHub; `git push origin main` when you are happy.

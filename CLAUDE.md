# Project rules

A FastAPI backend that answers questions over PDFs the user uploads, with citations. Read `docs/spec.md` for the design and `docs/decisions.md` for why each choice was made. Do not rely on memory of past sessions: those two files are the record.

## Hard constraints (from the brief)

- FastAPI for the API. Mistral AI API for embeddings and language models.
- No external library for search or RAG. BM25, cosine similarity and rank fusion are written in this repo with NumPy.
- No third-party vector database. The index is NumPy arrays and JSON on disk.
- Designed for under 1,000 PDFs.
- Never commit API keys. Read `MISTRAL_API_KEY` from the environment. `.env` is in `.gitignore`.

## Code rules

- One module per pipeline stage: extraction, OCR, chunking, indexing, intent, rewrite, retrieval, fusion, rerank, generation.
- No industry-specific logic anywhere. Anything that varies by document set is in the settings file.
- Typed request and response models. The query response includes the answer, citations, retrieved chunks, intent and latency.
- Add tests with the code they cover. Chunking and rank fusion always have tests.
- Keep functions small enough to explain in an interview.

## Documentation rules

- Plan changes go into `docs/spec.md` before the code changes.
- `docs/decisions.md` records product, use case, stack and build-technology decisions only. Working-process rules live in this file, not in the log.
- Every decision change is logged in `docs/decisions.md`, following its "How to change a decision" section.
- Change a decision by editing its entry in place and adding a History line: the date, what it used to be, why it changed and the evidence (what was tested, the numbers, the commit). Move the old choice into "Rejected".
- Log results that confirm a decision and experiments that failed, not only changes.
- The README describes only what works. Keep the "(planned)" tag on anything not yet built and tested.

## Commit rules

- One logical change per commit, with a message that says what changed and why.
- The code, spec and decision-log changes for one change go in the same commit.
- Commit as you go. Do not rewrite history to make it look different from what happened.

## Working in phases

Work one phase at a time. At the start of a phase, read the spec, state a plan and wait for approval before writing code.

At the end of each phase, check all of these before moving on:
- Tests pass and the app runs.
- `docs/spec.md` matches what was built.
- Any decision that changed after testing is logged in `docs/decisions.md` with its evidence.
- The README reflects only what works.
- Everything is committed with a clear message.

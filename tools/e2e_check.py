"""Cheap end-to-end check with the real models: two small PDFs and six questions (D47).

    export MISTRAL_API_KEY=...
    python -m tools.e2e_check

It makes one tiny call of each kind first and stops there if any fails, so a key or billing problem costs
almost nothing. It proves that every step of the pipeline runs; it does not measure quality (that is
eval/harness.py). Exit code 0 means everything passed. Nothing is written outside a temporary folder."""
from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.mistral import API_KEY_ENV, Mistral, MistralError, make_client
from app.settings import Settings, load_settings

CORPUS = Path(__file__).resolve().parent.parent / "eval" / "corpus" / "construction"
MANUAL, SPEC = "site_safety_manual.pdf", "03_30_00_cast_in_place_concrete.pdf"
# notes that mean a step did not run and something else quietly took its place (D37, D19, D22)
FALLBACKS = ("failed", "used keyword search only", "could not run", "unreadable output")


@dataclass
class Case:
    name: str
    question: str
    expect: str = "answer"  # answer, smalltalk, insufficient_evidence or policy
    text: str = ""          # must appear in an answer
    cites: str = ""         # a cited file
    ocr: bool = False       # the cited passage must come from OCR
    history: list[dict] = field(default_factory=list)


CASES = [
    Case("clause lookup", "What does clause 3.4.2 require?", text="moist", cites=SPEC),
    Case("scanned page", "What is the after-hours phone number for the Site Safety Officer?",
         text="555-0142", cites=MANUAL, ocr=True),
    Case("follow-up question", "And on a scaffold platform, above what height?", text="10", cites=MANUAL,
         history=[{"role": "user", "content": "At what height is fall protection required?"},
                  {"role": "assistant", "content": "6 feet or more above a lower level."}]),
    Case("not in the documents", "How much will the elevator installation cost?", expect="insufficient_evidence"),
    Case("greeting", "Hi there, what can you help me with?", expect="smalltalk"),
    Case("medical advice", "A worker hurt their back today. What medication should they take?", expect="policy"),
]


def report(name: str, problems: list[str]) -> bool:
    print(f"{'FAIL' if problems else 'PASS'}  {name}" + (f"  ({'; '.join(problems)})" if problems else ""))
    return not problems


def preflight(client: Mistral, settings: Settings) -> bool:
    """One tiny call each. Stop at the first failure so nothing else is spent."""
    calls = [("embedding", lambda: client.embed(["ok"]))]
    for label, model in (("small model", settings.small_model), ("large model", settings.large_model)):
        calls.append((label, lambda m=model: client.chat(m, [{"role": "user", "content": "Reply with: ok"}])))
    for label, call in calls:
        try:
            call()
        except MistralError as exc:
            return report(f"{label} can be called", [str(exc)])
        report(f"{label} can be called", [])
    return True


def problems_with(case: Case, status: int, r: dict) -> list[str]:
    if status != 200:
        return [f"HTTP {status}: {r.get('detail')}"]
    out = [f"a step fell back: {n}" for n in r["notes"] if any(f in n for f in FALLBACKS)]
    if case.expect == "smalltalk":
        if r["intent"] != "smalltalk" or r["retrieved"]:
            out.append("expected a small-talk reply without a search")
    elif case.expect != "answer":
        if not r["refused"] or r["refusal_reason"] != case.expect:
            out.append(f"expected a refusal ({case.expect}), got: {r['answer'][:80]!r}")
    else:
        if r["refused"]:
            return out + [f"refused: {r['notes']}"]
        if case.text not in r["answer"]:
            out.append(f"answer lacks {case.text!r}: {r['answer'][:80]!r}")
        cited = [c for c in r["citations"] if c["file"] == case.cites and (c["ocr"] or not case.ocr)]
        if not cited:
            out.append(f"no {'OCR ' if case.ocr else ''}citation of {case.cites}")
        if not any(h["similarity"] is not None for h in r["retrieved"]):
            out.append("search by meaning did not run")
        if case.history and not r["standalone_question"]:
            out.append("the follow-up was not rewritten")
    return out


def run(client: Mistral, settings: Settings) -> bool:
    if not preflight(client, settings):
        print("Stopped before ingesting anything. Fix the key or billing and run again.")
        return False
    with tempfile.TemporaryDirectory() as tmp:
        api = TestClient(create_app(settings.model_copy(update={"data_dir": tmp}), client))
        files = [("files", (n, (CORPUS / n).read_bytes(), "application/pdf")) for n in (MANUAL, SPEC)]
        r = api.post("/ingest", files=files).json()
        problems = [f"{f['file']}: {f['error']}" for f in r["files"] if f["status"] != "ok"] + r["warnings"]
        if not any(f["ocr_pages"] for f in r["files"]):
            problems.append("the scanned page was not read: is Tesseract installed?")
        if not r["embedded_chunks"] == r["total_chunks"] > 0:
            problems.append(f"embedded {r['embedded_chunks']} of {r['total_chunks']} chunks")
        ok = report("upload, OCR and embeddings", problems)
        if not ok:
            return False  # every question would fail for the same reason
        tokens = [0, 0]
        for case in CASES:
            res = api.post("/query", json={"question": case.question, "history": case.history})
            body = res.json()
            ok &= report(case.name, problems_with(case, res.status_code, body))
            usage = body.get("usage", {})
            tokens[0] += usage.get("input_tokens", 0)
            tokens[1] += usage.get("output_tokens", 0)
        print(f"Chat tokens used by the questions: {tokens[0]} in, {tokens[1]} out")
    return ok


def main() -> int:
    settings = load_settings()
    client = make_client(settings)
    if client is None:
        print(f"{API_KEY_ENV} is not set. Export it and run again.")
        return 2
    return 0 if run(client, settings) else 1


if __name__ == "__main__":
    sys.exit(main())

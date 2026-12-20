"""Check the pieces that need the real Mistral API. Run on your machine with the key set:

    export MISTRAL_API_KEY=...
    python -m tools.smoke_real

Each line prints PASS or FAIL. Nothing is written outside a temporary folder."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.mistral import API_KEY_ENV, HttpMistral, Mistral, MistralError, make_client
from app.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parent.parent


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    return ok


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5))


def model_names(client: HttpMistral) -> set[str]:
    r = client.http.get("/models")
    r.raise_for_status()
    return {m["id"] for m in r.json().get("data", [])}


def run(client: Mistral, settings: Settings, models: set[str] | None = None) -> bool:
    ok = True
    if models is not None:
        for label, name in (("embedding", settings.embed_model), ("small", settings.small_model), ("large", settings.large_model)):
            ok &= check(f"{label} model name is accepted: {name}", name in models)
    try:
        a, b, c = client.embed(["The deductible for wind damage is 2,500 dollars.",
                                "How much do I pay out of pocket for a storm claim?",
                                "The scaffold guardrail must be 42 inches high."])
        ok &= check("embeddings return vectors", len(a) == len(b) == len(c) > 100, f"dimension {len(a)}")
        close, far = cosine(a, b), cosine(a, c)
        ok &= check("a paraphrase is closer than an unrelated sentence", close > far, f"{close:.2f} vs {far:.2f}")
    except MistralError as exc:
        ok &= check("embeddings call", False, str(exc))
    for label, model in (("small", settings.small_model), ("large", settings.large_model)):
        try:
            r = client.chat(model, [{"role": "user", "content": 'Reply with the JSON {"ok": true} and nothing else.'}],
                            json_mode=True)
            ok &= check(f"{label} chat model answers in JSON mode", '"ok"' in r.text, r.text.strip()[:40])
        except MistralError as exc:
            ok &= check(f"{label} chat call", False, str(exc))
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(settings.model_copy(update={"data_dir": tmp}), client)
        api = TestClient(app)
        folder = ROOT / "eval" / "corpus" / "insurance_v2"
        files = [("files", (p.name, p.read_bytes(), "application/pdf")) for p in sorted(folder.glob("*.pdf"))]
        r = api.post("/ingest", files=files).json()
        ok &= check("ingest embeds every chunk", r["embedded_chunks"] == r["total_chunks"] > 0,
                    f"{r['embedded_chunks']}/{r['total_chunks']} {r['warnings']}")
        q = api.post("/query", json={"question": "What is the wind and hail deductible in the 2025 form?",
                                     "retrieval_only": True}).json()
        top = q["retrieved"][:3]
        ok &= check("hybrid search puts the 2025 form in the top 3",
                    any(h["file"] == "dwelling_form_2025_edition.pdf" for h in top),
                    ", ".join(f"{h['file']} p{h['page_start']}" for h in top) + f" {q['notes']}")
    return ok


def main() -> int:
    settings = load_settings()
    client = make_client(settings)
    if client is None:
        print(f"{API_KEY_ENV} is not set. Export it and run again.")
        return 2
    return 0 if run(client, settings, model_names(client)) else 1


if __name__ == "__main__":
    sys.exit(main())

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import create_app
from app.mistral import FakeMistral
from app.settings import Settings
from tests.test_retrieval import DOCS, settings_for


def ingest(api, *items):
    return api.post("/ingest", files=[("files", (n, d, "application/pdf")) for n, d in items])


def test_empty_file_and_not_a_pdf_are_reported_per_file_and_good_files_still_load(tmp_path):
    api = TestClient(create_app(settings_for(tmp_path), FakeMistral()))
    r = ingest(api, ("empty.pdf", b""), ("notes.pdf", b"this is plain text"), ("auto.pdf", DOCS["auto.pdf"])).json()
    by = {f["file"]: f for f in r["files"]}
    assert by["empty.pdf"]["status"] == "error" and "empty" in by["empty.pdf"]["error"]
    assert by["notes.pdf"]["status"] == "error" and by["notes.pdf"]["error"]
    assert by["auto.pdf"]["status"] == "ok" and r["total_chunks"] == by["auto.pdf"]["chunks"] > 0


def test_a_file_over_the_size_limit_is_refused_without_reading_it(tmp_path):
    api = TestClient(create_app(settings_for(tmp_path, max_upload_mb=0.001), FakeMistral()))
    r = ingest(api, ("auto.pdf", DOCS["auto.pdf"])).json()
    assert r["files"][0]["status"] == "error" and "limit" in r["files"][0]["error"] and r["total_chunks"] == 0


def test_an_unexpected_crash_in_one_file_does_not_lose_the_others(tmp_path, monkeypatch):
    real = main.ingest_pdf

    def flaky(store, name, data, settings):
        if name == "bad.pdf":
            raise RuntimeError("boom")
        return real(store, name, data, settings)

    monkeypatch.setattr(main, "ingest_pdf", flaky)
    api = TestClient(create_app(settings_for(tmp_path), FakeMistral()))
    r = ingest(api, ("bad.pdf", DOCS["auto.pdf"]), ("home.pdf", DOCS["home.pdf"])).json()
    assert [f["status"] for f in r["files"]] == ["error", "ok"] and "boom" in r["files"][0]["error"]


def test_directories_in_an_upload_name_are_dropped(tmp_path):
    api = TestClient(create_app(settings_for(tmp_path), FakeMistral()))
    r = ingest(api, ("../../etc/auto.pdf", DOCS["auto.pdf"]), ("C:\\temp\\home.pdf", DOCS["home.pdf"])).json()
    assert [f["file"] for f in r["files"]] == ["auto.pdf", "home.pdf"]
    assert not list(Path(tmp_path).rglob("auto.pdf"))  # nothing is written under the uploaded name


def test_reuploading_the_same_file_changes_nothing_and_a_changed_file_replaces_it(tmp_path):
    fake = FakeMistral()
    api = TestClient(create_app(settings_for(tmp_path), fake))
    first = ingest(api, ("auto.pdf", DOCS["auto.pdf"])).json()
    calls = len(fake.embed_calls)
    again = ingest(api, ("auto.pdf", DOCS["auto.pdf"])).json()
    assert again["total_chunks"] == first["total_chunks"] and len(fake.embed_calls) == calls
    other = ingest(api, ("auto.pdf", DOCS["home.pdf"])).json()
    assert other["total_chunks"] == other["files"][0]["chunks"]  # replaced, not added to


def test_the_index_survives_a_restart_and_answers_without_re_embedding(tmp_path):
    fake = FakeMistral()
    s = settings_for(tmp_path, refuse_similarity=0.0, intent_check=False, evidence_check=False)
    ingest(TestClient(create_app(s, fake)), *DOCS.items())
    calls = len(fake.embed_calls)
    fake2 = FakeMistral(responder=lambda m, msgs, js: "Fifty thousand [1]")
    again = TestClient(create_app(s, fake2))
    assert len(again.get("/documents").json()["files"]) == 2
    r = again.post("/query", json={"question": "automobile liability limit"}).json()
    assert r["citations"] and fake2.embed_calls == [1]  # only the question is embedded


def test_questions_on_an_empty_store_are_refused_not_crashed(tmp_path):
    fake = FakeMistral(responder=lambda m, msgs, js: '{"intent": "question"}')
    api = TestClient(create_app(settings_for(tmp_path), fake))
    r = api.post("/query", json={"question": "anything at all"}).json()
    assert r["refused"] and r["refusal_reason"] == "insufficient_evidence" and r["retrieved"] == []


def test_a_very_long_question_and_odd_characters_do_not_break_search(tmp_path):
    fake = FakeMistral(responder=lambda m, msgs, js: '{"intent": "question"}' if js else "x [1]")
    s = settings_for(tmp_path, refuse_similarity=0.0)
    api = TestClient(create_app(s, fake))
    ingest(api, *DOCS.items())
    for q in ["automobile " * 2000, "💥 \u0000 <script>alert(1)</script> \\ ' \"", "$$$ %%% ???"]:
        assert api.post("/query", json={"question": q}).status_code == 200


def test_every_setting_in_the_defaults_file_exists_and_every_setting_is_used():
    names = set(Settings.model_fields)
    assert set(json.loads(Path("settings/default.json").read_text())) == names
    source = "\n".join(p.read_text() for p in Path("app").glob("*.py") if p.name != "settings.py")
    unused = sorted(n for n in names if f"settings.{n}" not in source and f"self.settings.{n}" not in source)
    assert unused == [], f"settings that nothing reads: {unused}"

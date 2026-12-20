import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.tokenizer import tokenize
from app.ingest import add_ocr, ingest_pdf
from app.main import create_app
from app.ocr import OCRUnavailable, OcrResult, paragraphs
from app.settings import Settings
from app.store import Store
from tests.test_extraction import body, make_pdf

ROOT = Path(__file__).resolve().parent.parent
CON = ROOT / "eval" / "corpus" / "construction_v2"
INS = ROOT / "eval" / "corpus" / "insurance_v2"
HAS_TESSERACT = shutil.which("tesseract") is not None


def settings_for(tmp_path):
    return Settings(data_dir=str(tmp_path / "data"))


def simple_pdf(word):
    page = body([f"The {word} clause says the deductible is 1,000 dollars for each covered loss in the policy."] * 4, 100)
    return make_pdf([page, body(["Second page also mentions the " + word + " clause."], 100)])


# ---------------------------------------------------------------- store
def test_ingest_stores_chunks_and_reports_counts(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    status = ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    store.commit()
    assert status.status == "ok" and status.pages == 2 and status.chunks == len(store.chunks) > 0
    assert store.bm25.size == len(store.chunks)


def test_the_store_survives_a_restart(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    store.commit()
    again = Store.load(s.data_dir, s)
    assert [c.text for c in again.chunks] == [c.text for c in store.chunks]
    assert again.files == store.files
    assert again.bm25.top(["alpha"], 3) == store.bm25.top(["alpha"], 3)


def test_an_unchanged_file_is_skipped_and_a_changed_file_replaces_the_old_chunks(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    first = ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    store.commit()
    before = list(store.chunks)
    again = ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    assert again.chunks == first.chunks and store.chunks == before
    ingest_pdf(store, "a.pdf", simple_pdf("omega"), s)
    store.commit()
    assert all("omega" in c.text for c in store.chunks[:1]) and not any("alpha" in c.text for c in store.chunks)


def test_two_files_keep_their_own_chunks(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    ingest_pdf(store, "b.pdf", simple_pdf("beta"), s)
    store.commit()
    assert {c.file for c in store.chunks} == {"a.pdf", "b.pdf"}
    top = store.bm25.top(["beta"], 1)[0][0]
    assert store.chunks[top].file == "b.pdf"


def test_a_file_that_is_not_a_pdf_is_an_error_and_does_not_stop_the_rest(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    bad = ingest_pdf(store, "bad.pdf", b"not a pdf", s)
    good = ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    assert bad.status == "error" and "bad.pdf" in bad.error and good.status == "ok"


def test_no_temporary_files_are_left_after_saving(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    store.commit()
    assert sorted(p.name for p in Path(s.data_dir).iterdir()) == ["bm25.npz", "chunks.jsonl", "files.json", "tokenizer.txt", "vocab.json"]


def test_a_store_whose_index_disagrees_with_its_chunks_is_rebuilt(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    ingest_pdf(store, "a.pdf", simple_pdf("alpha"), s)
    store.commit()
    (Path(s.data_dir) / "bm25.npz").unlink()
    assert Store.load(s.data_dir, s).bm25.size == len(store.chunks)


# ---------------------------------------------------------------- OCR logic with a fake reader
def blank_doc_bytes():
    import pymupdf
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.new_page().insert_text((72, 100), "Typed text on the second page of the file, long enough to count.", fontsize=11)
    data = pdf.tobytes()
    pdf.close()
    return data


def test_ocr_text_becomes_paragraphs_on_its_page_and_marks_the_chunks(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    reader = lambda data, nums, st: {n: OcrResult("Line one of the scan\nline two.\n\nSecond block 555-0178", 90.0) for n in nums}  # noqa: E731
    status = ingest_pdf(store, "scan.pdf", blank_doc_bytes(), s, reader)
    assert status.ocr_pages == 1 and status.unreadable_pages == []
    assert any(c.ocr and "555-0178" in c.text for c in store.chunks)
    assert any("Typed text" in c.text for c in store.chunks)  # the typed page is still read


def test_low_confidence_or_missing_tesseract_makes_the_page_unreadable_not_fatal(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    low = lambda data, nums, st: {n: OcrResult("smudge", 12.0) for n in nums}  # noqa: E731
    assert ingest_pdf(store, "a.pdf", blank_doc_bytes(), s, low).unreadable_pages == [1]

    def missing(data, nums, st):
        raise OCRUnavailable("no tesseract")

    status = ingest_pdf(store, "b.pdf", blank_doc_bytes(), s, missing)
    assert status.status == "ok" and status.unreadable_pages == [1] and status.chunks > 0


def test_a_page_where_ocr_finds_nothing_is_blank_not_unreadable(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    empty = lambda data, nums, st: {n: OcrResult("", 0.0) for n in nums}  # noqa: E731
    status = ingest_pdf(store, "a.pdf", blank_doc_bytes(), s, empty)
    assert status.unreadable_pages == [] and status.ocr_pages == 0 and status.chunks > 0


def test_paragraph_splitting_joins_lines_inside_a_block():
    assert paragraphs("a b\nc\n\n\nd\n\n  \ne f") == ["a b c", "d", "e f"]


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract is not installed")
def test_real_ocr_reads_the_generated_scanned_page(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    status = ingest_pdf(store, "scaffold.pdf", (CON / "scaffold_safety_questions_and_answers.pdf").read_bytes(), s)
    assert status.ocr_pages == 1 and status.unreadable_pages == []
    assert any(c.ocr and "555-0178" in c.text for c in store.chunks)


# ---------------------------------------------------------------- the API end to end
def api(tmp_path):
    return TestClient(create_app(settings_for(tmp_path)))


def upload(client, *named):
    return client.post("/ingest", files=[("files", (n, d, "application/pdf")) for n, d in named])


def test_ingest_then_retrieval_only_query_returns_the_right_page(tmp_path):
    client = api(tmp_path)
    r = upload(client, ("form25.pdf", (INS / "dwelling_form_2025_edition.pdf").read_bytes()))
    assert r.status_code == 200 and r.json()["files"][0]["status"] == "ok"
    q = client.post("/query", json={"question": "What is the wind and hail deductible?", "retrieval_only": True})
    body_ = q.json()
    assert q.status_code == 200 and body_["intent"] == "question" and body_["answer"] == ""
    top = body_["retrieved"][0]
    assert top["file"] == "form25.pdf" and top["page_start"] <= 7 <= top["page_end"] + 3
    assert "2,500" in top["text"] or any("2,500" in h["text"] for h in body_["retrieved"])
    assert body_["retrieved"][0]["score"] >= body_["retrieved"][-1]["score"] > 0


def test_query_on_an_empty_store_returns_no_hits(tmp_path):
    q = api(tmp_path).post("/query", json={"question": "anything", "retrieval_only": True})
    assert q.status_code == 200 and q.json()["retrieved"] == []


def test_a_new_app_instance_sees_what_was_ingested(tmp_path):
    upload(api(tmp_path), ("a.pdf", simple_pdf("alpha")))
    q = api(tmp_path).post("/query", json={"question": "alpha clause", "retrieval_only": True})
    assert q.json()["retrieved"][0]["file"] == "a.pdf"


def test_ingest_reports_each_file_and_an_error_does_not_block_the_others(tmp_path):
    r = upload(api(tmp_path), ("bad.pdf", b"nope"), ("a.pdf", simple_pdf("alpha")))
    assert [f["status"] for f in r.json()["files"]] == ["error", "ok"]


def test_an_index_built_by_an_older_tokenizer_is_rebuilt(tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    ingest_pdf(store, "a.pdf", simple_pdf("deductibles"), s)
    store.commit()
    (Path(s.data_dir) / "tokenizer.txt").unlink()  # as saved before versions were recorded
    store.bm25.vocab.clear()
    store.bm25.save(Path(s.data_dir))
    assert Store.load(s.data_dir, s).bm25.top(tokenize("deductible"), 5)

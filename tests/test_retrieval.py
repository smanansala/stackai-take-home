import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.chunking import Chunk
from app.ingest import ingest_pdf
from app.main import create_app
from app.mistral import FakeMistral, MistralError
from app.retrieval import dedupe, search
from app.settings import Settings
from app.store import Store
from tests.test_extraction import body, make_pdf

SYN = [{"car", "automobile", "vehicle"}]


def pdf_about(*sentences):
    page = body(list(sentences), 100)
    return make_pdf([page, body(["Closing page of the document with a plain sentence."], 100)])


def settings_for(tmp_path, **kw):
    return Settings(data_dir=str(tmp_path / "data"), **kw)


def build(tmp_path, client, docs, **kw):
    s = settings_for(tmp_path, **kw)
    store = Store(s.data_dir, s)
    for name, data in docs.items():
        ingest_pdf(store, name, data, s)
    store.commit(client)
    return store, s


DOCS = {
    "auto.pdf": pdf_about("The automobile liability limit is 50,000 dollars for each accident on the road."),
    "home.pdf": pdf_about("The dwelling fire limit is 200,000 dollars for each loss at the insured house."),
}


# ---------------------------------------------------------------- embeddings cache (D36)
def test_every_chunk_is_embedded_once_and_the_cache_is_reused(tmp_path):
    fake = FakeMistral()
    store, s = build(tmp_path, fake, DOCS)
    assert store.embeddings is not None and store.embeddings.shape == (len(store.chunks), FakeMistral.DIM)
    assert np.allclose(np.linalg.norm(store.embeddings, axis=1), 1.0, atol=1e-5)
    first = sum(fake.embed_calls)
    store.commit(fake)
    assert sum(fake.embed_calls) == first  # nothing new to embed


def test_only_new_chunks_are_embedded_when_a_file_changes_and_old_vectors_are_dropped(tmp_path):
    fake = FakeMistral()
    store, s = build(tmp_path, fake, DOCS)
    n = len(store.chunks)
    before = sum(fake.embed_calls)
    ingest_pdf(store, "home.pdf", pdf_about("The dwelling fire limit is 300,000 dollars for each loss."), s)
    store.commit(fake)
    added = sum(fake.embed_calls) - before
    assert 0 < added < n
    assert store.embeddings.shape[0] == len(store.chunks) and len(store.cache) == len({store.key(c) for c in store.chunks})


def test_embeddings_survive_a_restart_without_new_calls(tmp_path):
    fake = FakeMistral()
    store, s = build(tmp_path, fake, DOCS)
    again = Store.load(s.data_dir, s)
    assert again.embeddings is not None and np.allclose(again.embeddings, store.embeddings)
    calls = sum(fake.embed_calls)
    again.commit(fake)
    assert sum(fake.embed_calls) == calls


def test_a_failure_part_way_keeps_progress_and_leaves_keyword_search_working(tmp_path):
    class Flaky(FakeMistral):
        def embed(self, texts):
            if self.embed_calls:
                raise MistralError("boom")
            return super().embed(texts)

    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    for name, data in DOCS.items():
        ingest_pdf(store, name, data, s)
    flaky = Flaky()
    store.rebuild()
    store.update_embeddings(flaky, batch=1)
    assert store.embed_error == "boom" and store.embeddings is None and 0 < store.embedded_count() < len(store.chunks)
    hits, notes = search(store, "automobile liability", s, flaky)
    assert hits and any("not all embedded" in n for n in notes)
    store.update_embeddings(FakeMistral(), batch=1)  # the next ingest finishes the job
    assert store.embeddings is not None and store.embed_error is None


# ---------------------------------------------------------------- search modes
def test_keywords_miss_a_synonym_and_hybrid_finds_it(tmp_path):
    fake = FakeMistral(synonyms=SYN)
    store, s = build(tmp_path, fake, DOCS, retrieval_mode="keywords")
    assert search(store, "car liability limit", s, fake)[0][0].file == "auto.pdf"  # "liability limit" is shared
    s_hyb = settings_for(tmp_path, retrieval_mode="hybrid")
    hits, notes = search(store, "car", s_hyb, fake)
    assert not notes and hits[0].file == "auto.pdf"
    assert search(store, "car", settings_for(tmp_path, retrieval_mode="keywords"), fake)[0] == []


def test_embedding_only_mode_returns_similarity_and_keywords_mode_does_not(tmp_path):
    fake = FakeMistral(synonyms=SYN)
    store, s = build(tmp_path, fake, DOCS)
    emb, _ = search(store, "car accident", settings_for(tmp_path, retrieval_mode="embeddings"), fake)
    kw, _ = search(store, "car accident", settings_for(tmp_path, retrieval_mode="keywords"), fake)
    assert emb[0].similarity is not None and emb[0].similarity >= emb[-1].similarity
    assert all(h.similarity is None for h in kw)


def test_hybrid_score_is_the_rank_fusion_score(tmp_path):
    fake = FakeMistral()
    store, s = build(tmp_path, fake, DOCS)
    hits, _ = search(store, "dwelling fire limit", s, fake)
    best = hits[0]
    assert best.file == "home.pdf" and best.score == pytest.approx(round(2 / (s.rrf_k + 1), 5), abs=1e-5)
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_no_client_falls_back_to_keywords_with_a_note(tmp_path):
    store, s = build(tmp_path, None, DOCS)
    hits, notes = search(store, "automobile", s, None)
    assert hits[0].file == "auto.pdf" and notes == ["no Mistral client: used keyword search only"]


def test_a_failing_query_embedding_falls_back_with_a_note(tmp_path):
    store, s = build(tmp_path, FakeMistral(), DOCS)

    class Down(FakeMistral):
        def embed(self, texts):
            raise MistralError("offline")

    hits, notes = search(store, "automobile", s, Down())
    assert hits and "offline" in notes[0]


def test_an_empty_store_gives_no_hits(tmp_path):
    s = settings_for(tmp_path)
    assert search(Store(s.data_dir, s), "anything", s, FakeMistral()) == ([], ["chunks are not all embedded yet: used keyword search only"])


# ---------------------------------------------------------------- dedupe (D18)
def make_store_with(chunks, tmp_path):
    s = settings_for(tmp_path)
    store = Store(s.data_dir, s)
    store.chunks = chunks
    return store


def chunk(i, file, text):
    return Chunk(file, i, text, "ctx", 1, 1, [], "text")


def test_exact_repeats_in_one_file_are_dropped_but_other_files_and_near_copies_stay(tmp_path):
    store = make_store_with([
        chunk(0, "a.pdf", "The deductible is 1,000."), chunk(1, "a.pdf", "The  deductible is 1,000. "),
        chunk(2, "b.pdf", "The deductible is 1,000."), chunk(3, "a.pdf", "The deductible is 2,500."),
    ], tmp_path)
    assert dedupe(store, [0, 1, 2, 3]) == [0, 2, 3]


# ---------------------------------------------------------------- API
def test_ingest_reports_embedding_progress_and_warns_without_a_key(tmp_path):
    fake = FakeMistral()
    client = TestClient(create_app(settings_for(tmp_path), fake))
    r = client.post("/ingest", files=[("files", ("a.pdf", DOCS["auto.pdf"], "application/pdf"))]).json()
    assert r["embedded_chunks"] == r["total_chunks"] > 0 and r["warnings"] == []
    keyless = TestClient(create_app(settings_for(tmp_path / "other"), None))
    r2 = keyless.post("/ingest", files=[("files", ("a.pdf", DOCS["auto.pdf"], "application/pdf"))]).json()
    assert r2["embedded_chunks"] == 0 and "MISTRAL_API_KEY" in r2["warnings"][0]


def test_query_returns_notes_and_hybrid_hits(tmp_path):
    fake = FakeMistral(synonyms=SYN)
    client = TestClient(create_app(settings_for(tmp_path), fake))
    client.post("/ingest", files=[("files", (n, d, "application/pdf")) for n, d in DOCS.items()])
    r = client.post("/query", json={"question": "car", "retrieval_only": True}).json()
    assert r["retrieved"][0]["file"] == "auto.pdf" and r["retrieved"][0]["similarity"] is not None and r["notes"] == []


# ---------------------------------------------------------------- the real-key smoke script, run against the fake
def test_the_smoke_script_runs_end_to_end_with_the_fake(capsys):
    from tools.smoke_real import run
    fake = FakeMistral(synonyms=SYN, responder=lambda model, msgs, js: '{"ok": true}')
    run(fake, Settings(), None)  # the paraphrase check may differ with hashed vectors
    out = capsys.readouterr().out
    assert "ingest embeds every chunk" in out and "PASS  ingest embeds every chunk" in out
    assert "hybrid search puts the 2025 form in the top 3" in out and "chat model answers in JSON mode" in out

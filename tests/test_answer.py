import pytest
from fastapi.testclient import TestClient

from app.answer import neighbors
from app.chunking import Chunk, context_prefix
from app.store import Store
from app.answer import NO_ANSWER, build_messages, cited_numbers, clean_answer, evidence_note, keyword_coverage
from app.main import create_app
from app.mistral import FakeMistral, MistralError
from app.models import RetrievedChunk
from app.settings import Settings
from tests.test_retrieval import DOCS, SYN, build, settings_for


def hit(n, file="a.pdf", p=1, sim=None, text="text", heading=None):
    return RetrievedChunk(file=file, page_start=p, page_end=p, text=text, similarity=sim,
                          heading_path=heading or [], ingested_at="2026-12-20")


# ---------------------------------------------------------------- citation parsing
def test_cited_numbers_in_first_use_order_with_lists_and_repeats():
    assert cited_numbers("A [2]. B [1, 3] and again [2][4].") == [2, 1, 3, 4]
    assert cited_numbers("no marks, an array[x] and a year [2024a]") == []


def test_clean_answer_drops_numbers_that_were_never_sources():
    text, valid, dropped = clean_answer("Limit is 5 [1]. Other [7]. Both [2, 9].", 3)
    assert valid == [1, 2] and dropped == [7, 9]
    assert "[7]" not in text and "[9]" not in text and "[1]" in text and "[2]" in text


def test_the_prompt_numbers_sources_from_one_and_names_file_pages_and_section():
    a = hit(1, "a.pdf", 4, text="Alpha text", heading=["Part 1", "Limits"])
    b = RetrievedChunk(file="b.pdf", page_start=2, page_end=3, text="Beta text")
    system, user = build_messages("What?", [a, b])
    assert system["role"] == "system" and NO_ANSWER in system["content"]
    assert "[1] a.pdf, page 4, section: Part 1 > Limits\nAlpha text" in user["content"]
    assert "[2] b.pdf, pages 2-3\nBeta text" in user["content"] and user["content"].endswith("Question: What?")


# ---------------------------------------------------------------- the refusal rule (D21)
def test_similarity_below_the_threshold_refuses_and_at_or_above_does_not(tmp_path):
    store, s = build(tmp_path, FakeMistral(), DOCS)
    s = s.model_copy(update={"refuse_similarity": 0.5})
    assert evidence_note(store, "q", [hit(0, sim=0.49), hit(1, sim=0.2)], s) is not None
    assert evidence_note(store, "q", [hit(0, sim=0.2), hit(1, sim=0.5)], s) is None  # the best chunk counts
    assert evidence_note(store, "q", [], s) == "nothing was retrieved"


def test_without_embeddings_the_weighted_keyword_coverage_decides(tmp_path):
    store, s = build(tmp_path, None, DOCS)
    on_topic = "The automobile liability limit is 50,000 dollars for each accident."
    assert keyword_coverage(store, "automobile liability limit", on_topic) == pytest.approx(1.0)
    assert keyword_coverage(store, "helicopter pilot licence", on_topic) == 0.0
    assert evidence_note(store, "automobile liability limit", [hit(0, text=on_topic)], s) is None
    assert evidence_note(store, "helicopter pilot licence", [hit(0, text=on_topic)], s) is not None
    # question filler is ignored
    assert keyword_coverage(store, "what is the automobile liability limit", on_topic) == pytest.approx(1.0)


# ---------------------------------------------------------------- the whole path
def scripted(reply):
    return FakeMistral(synonyms=SYN, responder=lambda model, msgs, js: reply(msgs) if callable(reply) else reply)


def make_client(tmp_path, fake, **kw):
    # The fake's hashed vectors give low cosines, so tests that want an answer lower the floor.
    kw.setdefault("refuse_similarity", 0.0)
    kw.setdefault("intent_check", False)  # these tests are about the answer step alone; test_pipeline.py covers the rest
    kw.setdefault("evidence_check", False)
    api = TestClient(create_app(settings_for(tmp_path, **kw), fake))
    api.post("/ingest", files=[("files", (n, d, "application/pdf")) for n, d in DOCS.items()])
    return api


def test_a_cited_answer_maps_to_the_cited_chunk_with_ingestion_date_and_usage(tmp_path):
    def reply(msgs):
        user = msgs[-1]["content"]
        number = next(line.split("]")[0][1:] for line in user.splitlines() if line.startswith("[") and "auto.pdf" in line)
        return f"The limit is 50,000 dollars per accident. [{number}]"

    api = make_client(tmp_path, scripted(reply))
    r = api.post("/query", json={"question": "automobile liability limit per accident"}).json()
    assert not r["refused"] and r["answer"].startswith("The limit is 50,000")
    assert [c["file"] for c in r["citations"]] == ["auto.pdf"]
    assert r["citations"][0]["page"] == r["citations"][0]["page_start"] and r["citations"][0]["ingested_at"]
    assert r["usage"]["input_tokens"] > 0 and r["usage"]["output_tokens"] > 0 and r["retrieved"]


def test_the_model_cannot_cite_a_source_it_was_not_given(tmp_path):
    api = make_client(tmp_path, scripted("Fifty thousand [1][99]"))
    r = api.post("/query", json={"question": "automobile liability limit"}).json()
    assert len(r["citations"]) == 1 and any("99" in n for n in r["notes"]) and "[99]" not in r["answer"]


def test_the_model_saying_no_answer_becomes_a_refusal_with_retrieved_chunks_kept(tmp_path):
    api = make_client(tmp_path, scripted(NO_ANSWER))
    r = api.post("/query", json={"question": "automobile liability limit"}).json()
    assert r["refused"] and r["refusal_reason"] == "insufficient_evidence" and r["citations"] == [] and r["retrieved"]
    assert r["usage"]["input_tokens"] > 0  # the call was made and is counted
    assert any("no answer in the sources" in n for n in r["notes"])
    # a model that hedges but still cites is refused as well: the marker wins
    api2 = make_client(tmp_path / "b", scripted(f"{NO_ANSWER} [1]"))
    r2 = api2.post("/query", json={"question": "automobile liability limit"}).json()
    assert r2["refused"] and r2["citations"] == []


def test_an_uncited_answer_is_withheld(tmp_path):
    api = make_client(tmp_path, scripted("It is probably fifty thousand."))
    r = api.post("/query", json={"question": "automobile liability limit"}).json()
    assert r["refused"] and r["citations"] == [] and any("without citing" in n for n in r["notes"])


def test_weak_evidence_refuses_without_calling_the_model(tmp_path):
    fake = scripted("never used [1]")
    api = make_client(tmp_path, fake, refuse_similarity=0.5)
    r = api.post("/query", json={"question": "quantum chromodynamics lattice gauge"}).json()
    assert r["refused"] and r["refusal_reason"] == "insufficient_evidence" and fake.chat_calls == []
    assert r["answer"] and r["usage"]["input_tokens"] == 0


def test_the_refusal_threshold_is_a_setting(tmp_path):
    fake = scripted("Fifty thousand [1]")
    question = {"question": "quantum chromodynamics lattice gauge"}
    strict = make_client(tmp_path / "s", fake, refuse_similarity=0.99)
    assert strict.post("/query", json=question).json()["refused"] and fake.chat_calls == []
    loose = make_client(tmp_path / "l", fake, refuse_similarity=-1.0)
    assert not loose.post("/query", json=question).json()["refused"] and len(fake.chat_calls) == 1


def test_a_model_failure_is_a_502_not_a_crash(tmp_path):
    def boom(msgs):
        raise MistralError("rate limited")

    api = make_client(tmp_path, scripted(boom))
    r = api.post("/query", json={"question": "automobile liability limit"})
    assert r.status_code == 502 and "rate limited" in r.json()["detail"]


def test_two_chunks_on_one_page_give_one_citation(tmp_path):
    api = make_client(tmp_path, scripted("A [1]. B [2]. C [1]."))
    r = api.post("/query", json={"question": "automobile liability limit accident"}).json()
    keys = [(c["file"], c["page_start"], c["page_end"]) for c in r["citations"]]
    assert len(keys) == len(set(keys))


def test_neighbors_of_the_top_results_come_from_the_same_file_only(tmp_path):
    s = Settings(neighbor_sources=1)
    store = Store(str(tmp_path), s)
    for name in ("a.pdf", "b.pdf"):
        chunks = [Chunk(file=name, chunk_index=i, text=f"{name} {i}", context="", page_start=1, page_end=1,
                        heading_path=[], kind="text", ocr=False, ingested_at="2026-12-20") for i in range(4)]
        store.replace_file(name, {}, chunks)
    hit = RetrievedChunk(file="b.pdf", page_start=1, page_end=1, text="b.pdf 0", chunk_index=0)
    assert [(n.file, n.chunk_index, n.neighbor) for n in neighbors(store, [hit], s)] == [("b.pdf", 1, True)]
    assert neighbors(store, [hit], Settings(neighbor_sources=0)) == []


def test_only_the_nearest_headings_label_a_passage():
    assert context_prefix("Manual", ["Stray", "Section 5", "Part 2"], 2) == "Manual > Section 5 > Part 2"
    assert context_prefix("Manual", ["Stray", "Part 2"], 0) == "Manual > Stray > Part 2"

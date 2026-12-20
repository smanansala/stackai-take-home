import json

import pytest
from fastapi.testclient import TestClient

from app.guard import EVIDENCE_PROMPT, INTENT_PROMPT, parse_json
from app.main import create_app
from app.mistral import FakeMistral, MistralError
from tests.test_retrieval import DOCS, SYN, settings_for


def brain(intent=None, evidence=None, answer="Fifty thousand dollars [1]", intent_raw=None, evidence_raw=None):
    """A scripted model that plays the three roles, told apart by the system prompt."""
    seen = {"intent": [], "evidence": [], "answer": []}

    def respond(model, msgs, json_mode):
        system = msgs[0]["content"]
        if system == INTENT_PROMPT:
            seen["intent"].append((model, msgs[-1]["content"], json_mode))
            if isinstance(intent_raw, Exception):
                raise intent_raw
            return intent_raw if intent_raw is not None else json.dumps(intent or {"intent": "question"})
        if system == EVIDENCE_PROMPT:
            seen["evidence"].append((model, msgs[-1]["content"], json_mode))
            return evidence_raw if evidence_raw is not None else json.dumps(evidence or {"unsupported": []})
        seen["answer"].append((model, msgs[-1]["content"], json_mode))
        return answer

    fake = FakeMistral(synonyms=SYN, responder=respond)
    fake.seen = seen
    return fake


def api_for(tmp_path, fake, **kw):
    kw.setdefault("refuse_similarity", 0.0)
    api = TestClient(create_app(settings_for(tmp_path, **kw), fake))
    api.post("/ingest", files=[("files", (n, d, "application/pdf")) for n, d in DOCS.items()])
    return api


Q = {"question": "automobile liability limit"}


# ---------------------------------------------------------------- JSON parsing
def test_parse_json_handles_fences_chatter_and_garbage():
    assert parse_json('{"a": 1}') == {"a": 1}
    assert parse_json('```json\n{"a": {"b": 2}}\n```') == {"a": {"b": 2}}
    assert parse_json('Sure! Here it is: {"a": 1} Hope that helps') == {"a": 1}
    assert parse_json("no object here") is None and parse_json("[1, 2]") is None and parse_json("{broken") is None


# ---------------------------------------------------------------- intent routing
def test_smalltalk_gets_a_reply_without_search_or_citations(tmp_path):
    fake = brain(intent={"intent": "smalltalk", "reply": "Hi! Ask me about your documents."})
    r = api_for(tmp_path, fake).post("/query", json={"question": "Hello!"}).json()
    assert r["intent"] == "smalltalk" and r["answer"].startswith("Hi!") and not r["refused"]
    assert r["citations"] == [] and r["retrieved"] == [] and fake.seen["answer"] == []
    assert fake.seen["intent"][0][0] == "mistral-small-latest" and r["usage"]["input_tokens"] > 0


@pytest.mark.parametrize("kind,phrase", [("pii", "personal details"), ("legal", "not legal advice"),
                                         ("medical", "not medical advice")])
def test_policy_requests_are_refused_with_the_reason_and_a_disclaimer(tmp_path, kind, phrase):
    fake = brain(intent={"intent": "policy", "policy_type": kind})
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert r["refused"] and r["refusal_reason"] == "policy" and phrase in r["answer"]
    assert r["citations"] == [] and fake.seen["answer"] == []


def test_an_unknown_policy_type_is_treated_as_a_question(tmp_path):
    fake = brain(intent={"intent": "policy", "policy_type": "astrology"})
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert r["refusal_reason"] != "policy" and r["citations"]


def test_the_rewritten_question_is_what_gets_searched_and_answered(tmp_path):
    fake = brain(intent={"intent": "question", "standalone_question": "automobile liability limit per accident"})
    history = [{"role": "user", "content": "Tell me about auto cover"}, {"role": "assistant", "content": "Sure."}]
    r = api_for(tmp_path, fake).post("/query", json={"question": "and the limit?", "history": history}).json()
    assert r["standalone_question"] == "automobile liability limit per accident"
    assert r["retrieved"][0]["file"] == "auto.pdf"
    assert "Question: automobile liability limit per accident" in fake.seen["answer"][0][1]
    sent = fake.seen["intent"][0][1]
    assert "user: Tell me about auto cover" in sent and sent.endswith("New message: and the limit?")


def test_history_is_cut_to_the_last_turns(tmp_path):
    fake = brain()
    history = [{"role": "user", "content": f"turn {i}"} for i in range(10)]
    api_for(tmp_path, fake, history_turns=2).post("/query", json={**Q, "history": history})
    sent = fake.seen["intent"][0][1]
    assert "turn 9" in sent and "turn 8" in sent and "turn 7" not in sent


@pytest.mark.parametrize("kwargs", [{"intent_raw": "I cannot decide"}, {"intent_raw": MistralError("down")},
                                    {"intent": {"intent": "question", "standalone_question": "   "}}])
def test_a_failed_or_unreadable_intent_step_still_searches_the_original_question(tmp_path, kwargs):
    fake = brain(**kwargs)
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert r["citations"] and r["standalone_question"] is None and not r["refused"]


def test_turning_the_intent_check_off_skips_the_call(tmp_path):
    fake = brain()
    api_for(tmp_path, fake, intent_check=False).post("/query", json=Q)
    assert fake.seen["intent"] == []


# ---------------------------------------------------------------- evidence check
def test_unsupported_claims_are_reported_and_the_answer_is_kept(tmp_path):
    fake = brain(evidence={"unsupported": ["a 10 percent surcharge"]})
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert r["unsupported_claims"] == ["a 10 percent surcharge"] and not r["refused"] and r["answer"]
    assert any("not supported" in n for n in r["notes"])
    assert "Answer:\nFifty thousand dollars [1]" in fake.seen["evidence"][0][1]


def test_a_clean_check_leaves_no_notes_and_counts_its_tokens(tmp_path):
    with_check = brain()
    r = api_for(tmp_path, with_check).post("/query", json=Q).json()
    without = brain()
    r2 = api_for(tmp_path / "x", without, evidence_check=False).post("/query", json=Q).json()
    assert r["unsupported_claims"] == [] and not any("claim" in n for n in r["notes"])
    assert r["usage"]["input_tokens"] > r2["usage"]["input_tokens"] and without.seen["evidence"] == []


def test_an_unreadable_evidence_check_is_noted_not_fatal(tmp_path):
    r = api_for(tmp_path, brain(evidence_raw="all good!")).post("/query", json=Q).json()
    assert "evidence check could not run" in r["notes"] and r["answer"] and not r["refused"]


def test_refused_answers_skip_the_evidence_check(tmp_path):
    fake = brain(answer="INSUFFICIENT_EVIDENCE")
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert r["refused"] and fake.seen["evidence"] == []


def test_usage_adds_up_all_three_calls(tmp_path):
    fake = brain()
    r = api_for(tmp_path, fake).post("/query", json=Q).json()
    assert len(fake.chat_calls) == 3
    words = lambda msgs: len(__import__("re").findall(r"\w+", " ".join(m["content"] for m in msgs)))
    assert r["usage"]["input_tokens"] == sum(words(m) for _, m, _ in fake.chat_calls)


def test_retrieval_only_never_calls_the_model(tmp_path):
    fake = brain()
    r = api_for(tmp_path, fake).post("/query", json={**Q, "retrieval_only": True}).json()
    assert r["retrieved"] and fake.chat_calls == []

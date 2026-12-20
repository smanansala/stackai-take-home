import json

import httpx
import pytest

from app.fusion import rrf
from app.mistral import FakeMistral, HttpMistral, MistralError, make_client
from app.settings import Settings


# ---------------------------------------------------------------- rank fusion
def test_rrf_scores_match_a_hand_calculation():
    out = dict(rrf([[10, 20, 30], [20, 10]], k=60))
    assert out[10] == pytest.approx(1 / 61 + 1 / 62)
    assert out[20] == pytest.approx(1 / 62 + 1 / 61)
    assert out[30] == pytest.approx(1 / 63)


def test_a_chunk_both_lists_like_beats_a_chunk_only_one_ranks_first():
    merged = rrf([[1, 2, 3], [4, 3, 5]])
    assert merged[0][0] == 3
    assert [i for i, _ in merged] == [3, 1, 4, 2, 5]  # ties keep first appearance


def test_rrf_with_one_list_keeps_its_order_and_with_none_is_empty():
    assert [i for i, _ in rrf([[7, 5, 9]])] == [7, 5, 9]
    assert rrf([]) == [] and rrf([[]]) == []


def test_a_smaller_k_rewards_the_top_rank_more():
    a = dict(rrf([[1, 2]], k=1))
    b = dict(rrf([[1, 2]], k=100))
    assert a[1] / a[2] > b[1] / b[2]


# ---------------------------------------------------------------- real client against a mock transport
def client_with(handler, **kw):
    settings = Settings(mistral_max_retries=kw.pop("retries", 3), embed_batch_size=kw.pop("batch", 2))
    sleeps = []
    c = HttpMistral("k", settings, transport=httpx.MockTransport(handler), sleep=sleeps.append)
    return c, sleeps


def test_embeddings_are_sent_in_batches_in_order_and_sorted_by_index():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body["input"])
        assert request.headers["authorization"] == "Bearer k" and body["model"] == "mistral-embed"
        data = [{"index": i, "embedding": [float(len(t)), 0.0]} for i, t in enumerate(body["input"])][::-1]
        return httpx.Response(200, json={"data": data, "usage": {"prompt_tokens": 5}})

    c, _ = client_with(handler)
    out = c.embed(["a", "bb", "ccc", "dddd", "e"])
    assert seen == [["a", "bb"], ["ccc", "dddd"], ["e"]]
    assert [v[0] for v in out] == [1.0, 2.0, 3.0, 4.0, 1.0] and c.input_tokens == 15


def test_a_rate_limit_is_retried_with_backoff_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, text="slow down")
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})

    c, sleeps = client_with(handler)
    assert c.embed(["x"]) == [[1.0]] and len(calls) == 3 and sleeps == [1.0, 2.0]


def test_retry_after_header_is_respected():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "7"}, text="")
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})

    c, sleeps = client_with(handler)
    c.embed(["x"])
    assert sleeps == [7.0]


def test_a_bad_key_fails_at_once_without_retrying():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, text="unauthorized")

    c, _ = client_with(handler)
    with pytest.raises(MistralError, match="401"):
        c.embed(["x"])
    assert len(calls) == 1


def test_giving_up_after_the_retries_names_the_last_error():
    c, sleeps = client_with(lambda r: httpx.Response(503, text="down"), retries=2)
    with pytest.raises(MistralError, match="3 attempts.*503"):
        c.embed(["x"])
    assert len(sleeps) == 3


def test_a_network_error_is_retried():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("boom")
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [2.0]}]})

    c, _ = client_with(handler)
    assert c.embed(["x"]) == [[2.0]]


def test_a_short_embedding_response_is_an_error():
    c, _ = client_with(lambda r: httpx.Response(200, json={"data": []}))
    with pytest.raises(MistralError, match="got 0"):
        c.embed(["x"])


def test_chat_sends_json_mode_and_returns_text_and_usage():
    def handler(request):
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"} and body["temperature"] == 0.0
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"a\": 1}"}}],
                                         "usage": {"prompt_tokens": 11, "completion_tokens": 3}})

    c, _ = client_with(handler)
    r = c.chat("mistral-small-latest", [{"role": "user", "content": "hi"}], json_mode=True)
    assert r.text == '{"a": 1}' and (r.input_tokens, r.output_tokens) == (11, 3)
    assert (c.input_tokens, c.output_tokens) == (11, 3)


def test_a_malformed_chat_response_is_an_error():
    c, _ = client_with(lambda r: httpx.Response(200, json={"choices": []}))
    with pytest.raises(MistralError, match="unexpected"):
        c.chat("m", [{"role": "user", "content": "hi"}])


def test_make_client_needs_the_key_in_the_environment(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    assert make_client(Settings()) is None
    monkeypatch.setenv("MISTRAL_API_KEY", "abc")
    assert isinstance(make_client(Settings()), HttpMistral)


# ---------------------------------------------------------------- the fake
def test_the_fake_embeds_deterministically_and_synonyms_land_close():
    fake = FakeMistral(synonyms=[{"car", "automobile"}])
    a, b, c = fake.embed(["red car", "red automobile", "blue house"])
    dot = lambda x, y: sum(p * q for p, q in zip(x, y))  # noqa: E731
    assert dot(a, b) == pytest.approx(1.0) and dot(a, c) < 0.5
    assert fake.embed(["red car"]) == [a]


def test_the_fake_chat_needs_a_responder():
    with pytest.raises(MistralError):
        FakeMistral().chat("m", [{"role": "user", "content": "hi"}])
    fake = FakeMistral(responder=lambda model, msgs, js: "ok")
    assert fake.chat("m", [{"role": "user", "content": "hi"}]).text == "ok"

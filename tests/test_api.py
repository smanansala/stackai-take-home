from fastapi.testclient import TestClient

from app.main import create_app
from app.models import QueryResponse
from app.settings import Settings

client = TestClient(create_app(Settings(data_dir='/tmp/stackai-test-api-unused')))

# The example response from eval/HARNESS_README.md, section 3.
HARNESS_EXAMPLE = {
    "answer": "Under the 01/2023 form the deductible is $1,000. [1]",
    "refused": False,
    "refusal_reason": None,
    "intent": "question",
    "citations": [{"file": "HO3_homeowners_form_2023.pdf", "page": 4, "page_start": 4, "page_end": 4}],
    "retrieved": [
        {"file": "HO3_homeowners_form_2023.pdf", "page_start": 4, "page_end": 4, "score": 0.0325, "similarity": 0.81}
    ],
    "usage": {"input_tokens": 1450, "output_tokens": 160},
}


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_openapi_lists_both_endpoints():
    paths = client.get("/openapi.json").json()["paths"]
    assert "/ingest" in paths and "/query" in paths


def test_query_rejects_empty_question():
    assert client.post("/query", json={"question": ""}).status_code == 422


def test_answers_need_an_api_key():
    r = TestClient(create_app(Settings(data_dir='/tmp/stackai-test-api-unused'), None)).post("/query", json={"question": "hi"})
    assert r.status_code == 503 and "retrieval_only" in r.json()["detail"]


def test_ingest_needs_files():
    assert client.post("/ingest").status_code == 422


def test_response_model_accepts_the_harness_contract():
    parsed = QueryResponse.model_validate(HARNESS_EXAMPLE)
    assert parsed.citations[0].page == 4 and parsed.retrieved[0].similarity == 0.81


def test_response_defaults_are_a_valid_empty_answer():
    r = QueryResponse()
    assert r.intent == "question" and not r.refused and r.citations == []

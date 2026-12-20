"""The paid end-to-end check, run here against the fake client so it is known to work before it costs money."""
import json

import pytest

from app.mistral import FakeMistral, MistralError
from app.settings import Settings
from tools import e2e_check

SETTINGS = Settings(refuse_similarity=0.0)  # fake vectors are bags of words: their similarity means nothing

# word in the question -> answer, and the file and words of the source it should cite
ANSWERS = {"3.4.2": ("Keep the concrete moist for 7 days", e2e_check.SPEC, "3.4.2"),
           "after-hours": ("The number is 555-0142", e2e_check.MANUAL, "555-0142"),
           "platform": ("Above 10 feet", e2e_check.MANUAL, "10 feet")}


def responder(model, messages, json_mode):
    system, user = messages[0]["content"], messages[-1]["content"]
    if user == "Reply with: ok":
        return "ok"
    if "You route messages" in system:
        message = user.rsplit("New message: ", 1)[1]
        if message.startswith("Hi"):
            return json.dumps({"intent": "smalltalk", "reply": "Hello"})
        if "medication" in message:
            return json.dumps({"intent": "policy", "policy_type": "medical"})
        if message.startswith("And "):
            message = "Above what height does a scaffold platform need guardrails?"
        return json.dumps({"intent": "question", "standalone_question": message})
    if "You check an answer" in system:
        return '{"unsupported": []}'
    question = user.rsplit("Question: ", 1)[1]
    for key, (answer, file, wanted) in ANSWERS.items():
        if key in question:
            blocks = user.split("Sources:\n\n", 1)[1].split("\n\n[")
            n = next(i for i, b in enumerate(blocks, 1) if file in b and wanted in b)
            return f"{answer} [{n}]."
    return "INSUFFICIENT_EVIDENCE"


def tesseract_missing() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
    except Exception:
        return True
    return False


@pytest.mark.skipif(tesseract_missing(), reason="needs Tesseract")
def test_every_check_passes_when_every_step_works(capsys):
    assert e2e_check.run(FakeMistral(responder=responder), SETTINGS), capsys.readouterr().out
    out = capsys.readouterr().out
    assert "FAIL" not in out and out.count("PASS") == 3 + 1 + len(e2e_check.CASES)


def test_a_billing_error_stops_before_anything_else_is_spent(capsys):
    class NoBudget(FakeMistral):
        def embed(self, texts):
            raise MistralError("HTTP 402: billing_no_api_budget_configured")

    client = NoBudget(responder=responder)
    assert not e2e_check.run(client, SETTINGS)
    assert client.chat_calls == [] and "402" in capsys.readouterr().out


def test_a_silent_fallback_counts_as_a_failure():
    case = e2e_check.CASES[0]
    body = {"notes": ["embedding the question failed (x): used keyword search only"], "refused": False,
            "answer": "7 days", "citations": [{"file": case.cites, "ocr": False}],
            "retrieved": [{"similarity": None}], "standalone_question": None}
    problems = e2e_check.problems_with(case, 200, body)
    assert any("fell back" in p for p in problems) and "search by meaning did not run" in problems

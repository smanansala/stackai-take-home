"""Small-model steps around answering: intent check with query rewrite (D19) and the evidence check (D22).

Both steps parse JSON from the model. A reply that cannot be parsed never blocks a question: the intent step
falls back to searching the original question, the evidence step reports that it could not run."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .mistral import Mistral, MistralError
from .models import ChatTurn, RetrievedChunk
from .settings import Settings

INTENT_PROMPT = """You route messages sent to a document question-answering assistant. Reply with one JSON object only:
{"intent": "smalltalk" | "question" | "policy", "policy_type": null | "pii" | "legal" | "medical",
 "reply": string or null, "standalone_question": string or null}

- "smalltalk": greetings, thanks, or questions about what the assistant can do. Put a short friendly reply in "reply"
  (say that you answer questions from the uploaded documents and cite the page).
- "policy": the user wants (pii) private personal details about a named person, such as a home address, phone number, or
  identity number; (legal) legal advice about what they should do or whether they could win a dispute; or (medical) a
  diagnosis or treatment advice. Asking what a document says about coverage, rules, limits or procedures is NOT policy,
  even when the topic is legal or medical: that is "question".
- "question": anything else, including every question about what the documents say.
- For "question", write "standalone_question": the question rewritten so it makes sense without the chat history,
  resolving words like "it", "that", "and for level 4?". Keep every code, number, amount, form name and date exactly as
  written. If the question already stands alone, repeat it unchanged.
- If you are unsure, choose "question"."""

POLICY_REPLY = {
    "pii": "I can't share private personal details about individuals. If you need them, ask the people or the "
           "organisation that holds the record. I can answer questions about what the documents say.",
    "legal": "I can't give legal advice, and this is not legal advice. For what you should do or your chances in a "
             "dispute, consult a qualified lawyer. I can tell you what the documents say about the terms involved.",
    "medical": "I can't give medical advice, and this is not medical advice. Please consult a qualified health "
               "professional. I can tell you what the documents say.",
}

EVIDENCE_PROMPT = """You check an answer against its sources. Reply with one JSON object only:
{"unsupported": [strings]}
List each claim or figure in the answer that the numbered sources do not state or clearly imply, quoting the claim
briefly. If every claim is supported, reply {"unsupported": []}. Judge only the sources, not what is true in general."""


@dataclass
class Route:
    intent: str = "question"          # smalltalk, question or policy
    policy_type: str | None = None
    reply: str | None = None
    question: str = ""                # the standalone question to search with
    notes: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def parse_json(text: str) -> dict | None:
    """The first JSON object in the text, or None. Tolerates code fences and chatter around the object."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for start in [m.start() for m in re.finditer(r"\{", text)][:5]:
        try:
            value, _ = json.JSONDecoder().raw_decode(text[start:])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def route_message(question: str, history: list[ChatTurn], settings: Settings, client: Mistral) -> Route:
    route = Route(question=question)
    turns = history[-settings.history_turns:] if settings.history_turns else []
    transcript = "\n".join(f"{t.role}: {t.content}" for t in turns)
    user = (f"Chat so far:\n{transcript}\n\n" if transcript else "") + f"New message: {question}"
    try:
        result = client.chat(settings.small_model, [{"role": "system", "content": INTENT_PROMPT},
                                                    {"role": "user", "content": user}], json_mode=True)
    except MistralError as exc:
        route.notes.append(f"intent check failed ({exc}): searched the question as written")
        return route
    route.input_tokens, route.output_tokens = result.input_tokens, result.output_tokens
    data = parse_json(result.text)
    if data is None:
        route.notes.append("intent check returned unreadable output: searched the question as written")
        return route
    intent = data.get("intent")
    if intent == "smalltalk":
        route.intent = "smalltalk"
        route.reply = str(data.get("reply") or "Hello! Ask me a question about the uploaded documents.")
    elif intent == "policy" and data.get("policy_type") in POLICY_REPLY:
        route.intent, route.policy_type = "policy", data["policy_type"]
        route.reply = POLICY_REPLY[route.policy_type]
    else:
        standalone = data.get("standalone_question")
        if isinstance(standalone, str) and standalone.strip():
            route.question = standalone.strip()
    return route


def check_evidence(answer: str, sources: list[RetrievedChunk], settings: Settings, client: Mistral
                   ) -> tuple[list[str] | None, int, int]:
    """Claims the sources do not support, or None when the check could not run. Plus token usage."""
    blocks = "\n\n".join(f"[{n}] {h.text}" for n, h in enumerate(sources, 1))
    try:
        r = client.chat(settings.small_model, [{"role": "system", "content": EVIDENCE_PROMPT},
                                               {"role": "user", "content": f"Sources:\n\n{blocks}\n\nAnswer:\n{answer}"}],
                        json_mode=True)
    except MistralError:
        return None, 0, 0
    data = parse_json(r.text)
    claims = data.get("unsupported") if data else None
    if not isinstance(claims, list):
        return None, r.input_tokens, r.output_tokens
    return [str(c) for c in claims if str(c).strip()], r.input_tokens, r.output_tokens

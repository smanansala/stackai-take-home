"""One question through the whole pipeline: route, search, answer, check (phase 6)."""
from __future__ import annotations

from .answer import answer, source_list
from .guard import check_evidence, route_message
from .mistral import Mistral
from .models import QueryRequest, QueryResponse, Usage
from .retrieval import search
from .settings import Settings
from .store import Store


def run_query(store: Store, request: QueryRequest, settings: Settings, client: Mistral) -> QueryResponse:
    tokens = [0, 0]
    notes: list[str] = []
    question = request.question
    if settings.intent_check:
        route = route_message(question, request.history, settings, client)
        tokens[0] += route.input_tokens
        tokens[1] += route.output_tokens
        notes += route.notes
        if route.intent == "smalltalk":
            return QueryResponse(answer=route.reply or "", intent="smalltalk", notes=notes,
                                 usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]))
        if route.intent == "policy":
            return QueryResponse(answer=route.reply or "", refused=True, refusal_reason="policy",
                                 notes=notes + [f"declined: {route.policy_type} request"],
                                 usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]))
        question = route.question
    hits, search_notes = search(store, question, settings, client)
    response = answer(store, question, hits, notes + search_notes, settings, client)
    response.standalone_question = question if question != request.question else None
    response.usage = Usage(input_tokens=response.usage.input_tokens + tokens[0],
                           output_tokens=response.usage.output_tokens + tokens[1])
    if settings.evidence_check and not response.refused:
        sources = source_list(response.retrieved, settings)
        unsupported, i, o = check_evidence(response.answer, sources, settings, client)
        response.usage.input_tokens += i
        response.usage.output_tokens += o
        if unsupported is None:
            response.notes.append("evidence check could not run")
        else:
            response.unsupported_claims = unsupported
            if unsupported:
                response.notes.append(f"{len(unsupported)} claim(s) in the answer are not supported by the sources")
    return response

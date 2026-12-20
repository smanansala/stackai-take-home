"""Mistral API access (D5). One small interface, a real HTTP client and a deterministic fake for tests.

Everything that talks to Mistral goes through `embed` and `chat`, so the rest of the app can be tested
without a key or a network."""
from __future__ import annotations

import hashlib
import math
import os
import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from .settings import Settings
from .tokenizer import stem, tokenize

API_KEY_ENV = "MISTRAL_API_KEY"


class MistralError(Exception):
    """The API call failed after retries, or the key is missing or rejected."""


@dataclass
class ChatResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class Mistral(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def chat(self, model: str, messages: list[dict], json_mode: bool = False,
             temperature: float = 0.0) -> ChatResult: ...


# ------------------------------------------------------------------ real client
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class HttpMistral:
    def __init__(self, api_key: str, settings: Settings, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self.sleep = sleep
        self.http = httpx.Client(base_url=settings.mistral_base_url.rstrip("/"), timeout=settings.mistral_timeout_s,
                                 headers={"Authorization": f"Bearer {api_key}"}, transport=transport)
        self.input_tokens = 0
        self.output_tokens = 0

    def _post(self, path: str, payload: dict) -> dict:
        last = "no attempt made"
        for attempt in range(self.settings.mistral_max_retries + 1):
            try:
                r = self.http.post(path, json=payload)
            except httpx.HTTPError as exc:
                last = f"network error: {exc}"
            else:
                if r.status_code == 200:
                    return r.json()
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code not in RETRY_STATUS:
                    raise MistralError(last)
                retry_after = r.headers.get("retry-after")
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    self.sleep(min(float(retry_after), 30.0))
                    continue
            self.sleep(min(2.0 ** attempt, 30.0))
        raise MistralError(f"Mistral {path} failed after {self.settings.mistral_max_retries + 1} attempts: {last}")

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        size = self.settings.embed_batch_size
        for i in range(0, len(texts), size):
            batch = texts[i:i + size]
            data = self._post("/embeddings", {"model": self.settings.embed_model, "input": batch})
            rows = sorted(data["data"], key=lambda d: d["index"])
            if len(rows) != len(batch):
                raise MistralError(f"asked for {len(batch)} embeddings, got {len(rows)}")
            out.extend(r["embedding"] for r in rows)
            self.input_tokens += data.get("usage", {}).get("prompt_tokens", 0)
        return out

    def chat(self, model: str, messages: list[dict], json_mode: bool = False, temperature: float = 0.0) -> ChatResult:
        payload: dict = {"model": model, "messages": messages, "temperature": temperature}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        data = self._post("/chat/completions", payload)
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise MistralError(f"unexpected chat response: {str(data)[:200]}") from exc
        usage = data.get("usage", {})
        result = ChatResult(text or "", usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        return result


def make_client(settings: Settings) -> Mistral | None:
    """The real client if MISTRAL_API_KEY is set, else None (the app then runs on keyword search)."""
    key = os.environ.get(API_KEY_ENV, "").strip()
    return HttpMistral(key, settings) if key else None


# ------------------------------------------------------------------ fake client (tests, offline runs)
class FakeMistral:
    """Deterministic stand-in. Embeddings are hashed bags of words, with optional synonym groups so that a
    test can make two different words mean the same thing. `responder(model, messages, json_mode)` scripts chat."""

    DIM = 256

    def __init__(self, synonyms: list[set[str]] | None = None,
                 responder: Callable[[str, list[dict], bool], str] | None = None):
        self.canon: dict[str, str] = {}
        for group in synonyms or []:
            first = sorted(group)[0]
            for word in group:
                self.canon[stem(word)] = stem(first)
        self.responder = responder
        self.embed_calls: list[int] = []
        self.chat_calls: list[tuple[str, list[dict], bool]] = []

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * self.DIM
        for term in tokenize(text):
            term = self.canon.get(term, term)
            h = int(hashlib.md5(term.encode()).hexdigest(), 16)
            v[h % self.DIM] += 1.0 if (h >> 8) % 2 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embed_calls.append(len(texts))
        return [self._vector(t) for t in texts]

    def chat(self, model: str, messages: list[dict], json_mode: bool = False, temperature: float = 0.0) -> ChatResult:
        self.chat_calls.append((model, messages, json_mode))
        if self.responder is None:
            raise MistralError("FakeMistral has no responder for chat")
        text = self.responder(model, messages, json_mode)
        words = len(re.findall(r"\w+", " ".join(m["content"] for m in messages)))
        return ChatResult(text, words, len(text.split()))

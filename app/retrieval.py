"""Keyword retrieval (phase 3). Embeddings and fusion join in phase 4."""
from __future__ import annotations

from .models import RetrievedChunk
from .store import Store
from .tokenizer import tokenize


def keyword_search(store: Store, question: str, k: int) -> list[RetrievedChunk]:
    hits = store.bm25.top(tokenize(question), k)
    out = []
    for number, score in hits:
        c = store.chunks[number]
        out.append(RetrievedChunk(file=c.file, page_start=c.page_start, page_end=c.page_end,
                                  heading_path=c.heading_path, text=c.text, score=round(score, 4), ocr=c.ocr))
    return out

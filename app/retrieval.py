"""Retrieval: keyword, embedding and hybrid search over the store (D16, D17, D18)."""
from __future__ import annotations

import re

import numpy as np

from .fusion import rrf
from .mistral import Mistral, MistralError
from .models import RetrievedChunk
from .settings import Settings
from .store import Store
from .tokenizer import tokenize


def keyword_ranking(store: Store, question: str, pool: int) -> list[int]:
    return [i for i, _ in store.bm25.top(tokenize(question), pool)]


def embedding_ranking(store: Store, query_vector: np.ndarray, pool: int) -> tuple[list[int], np.ndarray]:
    """Chunk numbers by cosine similarity, best first, and the similarity of every chunk."""
    sims = store.embeddings @ query_vector
    order = np.lexsort((np.arange(len(sims)), -sims))[:pool]
    return [int(i) for i in order], sims


def dedupe(store: Store, numbers: list[int]) -> list[int]:
    """Drop a chunk whose text is identical to a better-ranked chunk of the same file (D18).

    Only exact repeats go: near-identical chunks of different editions often differ in one number that matters."""
    seen: set[tuple[str, str]] = set()
    out = []
    for n in numbers:
        c = store.chunks[n]
        key = (c.file, re.sub(r"\s+", " ", c.text).strip().lower())
        if key not in seen:
            seen.add(key)
            out.append(n)
    return out


def search(store: Store, question: str, settings: Settings, client: Mistral | None,
           k: int | None = None) -> tuple[list[RetrievedChunk], list[str]]:
    """Top chunks for a question and notes about anything that fell back. Best first."""
    k = k or settings.retrieval_top_k
    notes: list[str] = []
    mode = settings.retrieval_mode
    sims = None
    lists: list[list[int]] = []
    if mode in ("embeddings", "hybrid"):
        if client is None:
            notes.append("no Mistral client: used keyword search only")
            mode = "keywords"
        elif store.embeddings is None:
            notes.append("chunks are not all embedded yet: used keyword search only")
            mode = "keywords"
        else:
            try:
                q = np.asarray(client.embed([question])[0], dtype=np.float32)
                ranking, sims = embedding_ranking(store, q / (np.linalg.norm(q) or 1.0), settings.candidate_pool)
                lists.append(ranking)
            except MistralError as exc:
                notes.append(f"embedding the question failed ({exc}): used keyword search only")
                mode = "keywords"
    if mode in ("keywords", "hybrid"):
        lists.append(keyword_ranking(store, question, settings.candidate_pool))
    if len(lists) == 2:
        fused = rrf(lists, settings.rrf_k)
        ranked = [(n, s) for n, s in fused]
    elif lists:
        only = lists[0]
        if mode == "embeddings":
            ranked = [(n, float(sims[n])) for n in only]
        else:
            scores = store.bm25.scores(tokenize(question))
            ranked = [(n, float(scores[n])) for n in only]
    else:
        ranked = []
    keep = dedupe(store, [n for n, _ in ranked])
    score = dict(ranked)
    out = []
    for n in keep[:k]:
        c = store.chunks[n]
        out.append(RetrievedChunk(file=c.file, page_start=c.page_start, page_end=c.page_end,
                                  heading_path=c.heading_path, text=c.text, score=round(score[n], 5),
                                  similarity=None if sims is None else round(float(sims[n]), 4), ocr=c.ocr,
                                  ingested_at=c.ingested_at or None, chunk_index=c.chunk_index))
    return out, notes


def keyword_search(store: Store, question: str, k: int) -> list[RetrievedChunk]:
    """Keyword-only search (phase 3 entry point, kept for the tests and tools)."""
    scores = store.bm25.scores(tokenize(question))
    return [RetrievedChunk(file=store.chunks[n].file, page_start=store.chunks[n].page_start,
                           page_end=store.chunks[n].page_end, heading_path=store.chunks[n].heading_path,
                           text=store.chunks[n].text, score=round(s, 4), ocr=store.chunks[n].ocr)
            for n, s in store.bm25.top(tokenize(question), k)]

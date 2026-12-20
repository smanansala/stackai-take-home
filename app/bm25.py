"""Okapi BM25 in NumPy (D34). No search library.

Postings are stored per term as arrays of chunk numbers and term frequencies, so scoring a query touches only
the chunks that contain a query term."""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

import numpy as np


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.vocab: dict[str, int] = {}
        self.doc_len = np.zeros(0, dtype=np.float64)
        self.avg_len = 0.0
        self.idf = np.zeros(0, dtype=np.float64)
        # CSR-style postings: term t owns entries offsets[t]:offsets[t + 1]
        self.offsets = np.zeros(1, dtype=np.int64)
        self.doc_ids = np.zeros(0, dtype=np.int32)
        self.freqs = np.zeros(0, dtype=np.float32)

    @property
    def size(self) -> int:
        return len(self.doc_len)

    # ------------------------------------------------------------ build
    @classmethod
    def build(cls, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> "BM25":
        index = cls(k1, b)
        n = len(docs)
        index.doc_len = np.array([len(d) for d in docs], dtype=np.float64)
        index.avg_len = float(index.doc_len.mean()) if n else 0.0
        postings: dict[str, list[tuple[int, int]]] = {}
        for doc_id, terms in enumerate(docs):
            for term, tf in Counter(terms).items():
                postings.setdefault(term, []).append((doc_id, tf))
        index.vocab = {t: i for i, t in enumerate(sorted(postings))}
        offsets, ids, freqs = [0], [], []
        df = np.zeros(len(index.vocab), dtype=np.float64)
        for term, t in index.vocab.items():
            entries = postings[term]
            ids.extend(d for d, _ in entries)
            freqs.extend(f for _, f in entries)
            offsets.append(len(ids))
            df[t] = len(entries)
        index.offsets = np.array(offsets, dtype=np.int64)
        index.doc_ids = np.array(ids, dtype=np.int32)
        index.freqs = np.array(freqs, dtype=np.float32)
        index.idf = np.log(1.0 + (n - df + 0.5) / (df + 0.5))
        return index

    # ------------------------------------------------------------ score
    def scores(self, query_terms: list[str]) -> np.ndarray:
        """BM25 score of every chunk for the query. Repeated query terms count once."""
        out = np.zeros(self.size, dtype=np.float64)
        for term in set(query_terms):
            t = self.vocab.get(term)
            if t is None:
                continue
            lo, hi = self.offsets[t], self.offsets[t + 1]
            ids, tf = self.doc_ids[lo:hi], self.freqs[lo:hi].astype(np.float64)
            norm = self.k1 * (1.0 - self.b + self.b * self.doc_len[ids] / (self.avg_len or 1.0))
            out[ids] += self.idf[t] * tf * (self.k1 + 1.0) / (tf + norm)
        return out

    def top(self, query_terms: list[str], k: int) -> list[tuple[int, float]]:
        """The k best (chunk number, score) pairs with a score above zero, best first. Ties keep chunk order."""
        s = self.scores(query_terms)
        if not len(s):
            return []
        order = np.lexsort((np.arange(len(s)), -s))[:k]
        return [(int(i), float(s[i])) for i in order if s[i] > 0]

    # ------------------------------------------------------------ disk
    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        tmp = directory / "bm25.tmp.npz"
        np.savez_compressed(tmp, doc_len=self.doc_len, idf=self.idf, offsets=self.offsets,
                            doc_ids=self.doc_ids, freqs=self.freqs, avg_len=np.array([self.avg_len]),
                            params=np.array([self.k1, self.b]))
        tmp.replace(directory / "bm25.npz")
        tmp_v = directory / "vocab.tmp.json"
        tmp_v.write_text(json.dumps(self.vocab))
        tmp_v.replace(directory / "vocab.json")

    @classmethod
    def load(cls, directory: Path) -> "BM25":
        with np.load(directory / "bm25.npz") as z:
            index = cls(float(z["params"][0]), float(z["params"][1]))
            index.doc_len, index.idf, index.offsets = z["doc_len"], z["idf"], z["offsets"]
            index.doc_ids, index.freqs, index.avg_len = z["doc_ids"], z["freqs"], float(z["avg_len"][0])
        index.vocab = json.loads((directory / "vocab.json").read_text())
        return index

    def check(self) -> bool:
        return math.isfinite(self.avg_len) and len(self.offsets) == len(self.vocab) + 1

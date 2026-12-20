"""Reciprocal rank fusion (D17)."""
from __future__ import annotations


def rrf(ranked_lists: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Merge ranked lists of chunk numbers. A chunk scores the sum over lists of 1 / (k + rank), rank from 1.

    Returns (chunk number, score) best first; equal scores keep the order of first appearance."""
    scores: dict[int, float] = {}
    first_seen: dict[int, int] = {}
    for ranking in ranked_lists:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(item, len(first_seen))
    return sorted(scores.items(), key=lambda kv: (-kv[1], first_seen[kv[0]]))

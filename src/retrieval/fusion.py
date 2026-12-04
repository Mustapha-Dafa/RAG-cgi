"""Reciprocal Rank Fusion of several ranked lists.

``rrf_score(d) = Σ_lists weight_l / (k + rank_l(d))`` with 1-based ranks; a document
missing from a list simply contributes nothing. Ties are broken deterministically:
best (smallest) rank first, then chunk_id, so the fused order never depends on the
iteration order of a dict.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .vectorstore import Hit


@dataclass
class FusedHit:
    chunk_id: str
    score: float                                   # RRF score
    payload: dict
    rank: int = 0
    ranks: dict[str, int] = field(default_factory=dict)      # source -> rank in that list
    scores: dict[str, float] = field(default_factory=dict)   # source -> raw score
    source: str = "rrf"
    rerank_score: float | None = None                        # filled by the rerank stage
    pinned: str = ""                                         # why this hit was pinned first

    def __repr__(self) -> str:
        return f"FusedHit({self.chunk_id}, rrf={self.score:.5f}, {self.ranks})"


def reciprocal_rank_fusion(lists: dict[str, list[Hit]], k: int = 60, top_n: int | None = None,
                           weights: dict[str, float] | None = None,
                           rank_offset=None) -> list[FusedHit]:
    """Fuse ``{"dense": [...], "bm25": [...]}`` into one ranked list.

    ``rank_offset(hit) -> float`` adds a constant to a document's rank *inside the
    formula only* (its reported rank does not change). That is how a prior over corpora
    is expressed in rank space: an offset of 10 makes an annex hit count as if it had
    been found ten places lower, without inventing a score scale.
    """
    if k < 0:
        raise ValueError("rrf k must be >= 0")
    fused: dict[str, FusedHit] = {}
    for source, hits in lists.items():
        weight = (weights or {}).get(source, 1.0)
        for position, hit in enumerate(hits, start=1):
            rank = hit.rank or position
            offset = rank_offset(hit) if rank_offset else 0.0
            entry = fused.get(hit.chunk_id)
            if entry is None:
                entry = fused[hit.chunk_id] = FusedHit(hit.chunk_id, 0.0, hit.payload)
            entry.score += weight / (k + rank + offset)
            entry.ranks[source] = rank
            entry.scores[source] = hit.score
    out = sorted(fused.values(),
                 key=lambda h: (-h.score, min(h.ranks.values()), h.chunk_id))
    for i, hit in enumerate(out, start=1):
        hit.rank = i
    return out[:top_n] if top_n else out

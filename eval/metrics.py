"""Retrieval metrics: pure functions over ranked id lists. No corpus, no model, no I/O.

All of them take ``ranked`` (a list of ids, best first, already de-duplicated) and
``gold`` (the set of relevant ids), and use binary relevance - the dataset of step 7a has
no graded labels, and an LLM is never used to judge a label.
"""
from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence


def dedup(ids: Iterable[str]) -> list[str]:
    """First occurrence wins (a chunk list maps to an article list this way)."""
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def hit_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    """1.0 if at least one gold id is in the top k."""
    gold = set(gold)
    return 1.0 if gold & set(ranked[:k]) else 0.0


def recall_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    """Share of the gold ids present in the top k."""
    gold = set(gold)
    if not gold:
        return 0.0
    return len(gold & set(ranked[:k])) / len(gold)


def precision_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    if k <= 0:
        return 0.0
    return len(set(gold) & set(ranked[:k])) / k


def reciprocal_rank(ranked: Sequence[str], gold: Iterable[str]) -> float:
    """1/rank of the first gold id (0 if none is retrieved)."""
    gold = set(gold)
    for i, id_ in enumerate(ranked, start=1):
        if id_ in gold:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    """Binary-relevance nDCG@k (log2 discount, ideal = all gold ids first)."""
    gold = set(gold)
    if not gold:
        return 0.0
    dcg = sum(1.0 / math.log2(i + 1) for i, id_ in enumerate(ranked[:k], start=1) if id_ in gold)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(gold), k) + 1))
    return dcg / ideal if ideal else 0.0


def question_metrics(ranked: Sequence[str], gold: Iterable[str],
                     ks: Sequence[int] = (1, 3, 5, 10)) -> dict[str, float]:
    """Every metric for one question."""
    gold = set(gold)
    out: dict[str, float] = {"mrr": reciprocal_rank(ranked, gold)}
    for k in ks:
        out[f"hit@{k}"] = hit_at_k(ranked, gold, k)
        out[f"recall@{k}"] = recall_at_k(ranked, gold, k)
        out[f"ndcg@{k}"] = ndcg_at_k(ranked, gold, k)
    return out


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def aggregate(per_question: Sequence[dict[str, float]]) -> dict[str, float]:
    """Macro average over questions, metric by metric."""
    if not per_question:
        return {}
    keys = sorted({k for row in per_question for k in row})
    return {k: mean([row[k] for row in per_question if k in row]) for k in keys}


def bootstrap_ci(values: Sequence[float], *, n_boot: int = 1000, alpha: float = 0.05,
                 seed: int = 2026) -> tuple[float, float]:
    """Percentile bootstrap CI of the mean. Deterministic for a given seed.

    On a set of ~60 questions a difference smaller than the CI width must not be read as
    an improvement; the report prints the interval next to every headline number.
    """
    if not values:
        return (0.0, 0.0)
    if len(values) == 1:
        return (float(values[0]), float(values[0]))
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        means.append(mean([values[rng.randrange(n)] for _ in range(n)]))
    means.sort()
    lo = means[int((alpha / 2) * (n_boot - 1))]
    hi = means[int((1 - alpha / 2) * (n_boot - 1))]
    return (lo, hi)


def quantiles(values: Sequence[float], qs: Sequence[float] = (0.0, 0.25, 0.5, 0.75, 1.0)
              ) -> dict[str, float]:
    if not values:
        return {f"p{int(q * 100)}": float("nan") for q in qs}
    s = sorted(values)
    return {f"p{int(q * 100)}": s[min(len(s) - 1, int(round(q * (len(s) - 1))))] for q in qs}

"""Retrieval metrics: how good one ranking is, given which products are relevant.

All three look only at the top `k` results, since that's what a shopper (or a model's context)
actually reads:

- **recall@k**: the share of the relevant products that are in the top k. "Did we find them?"
- **nDCG@k** (normalised discounted cumulative gain): each relevant result scores 1/log2(rank + 1),
  so rank 1 is worth 1, rank 3 is worth 0.5, and lower ranks less and less. The sum is divided by
  the best possible sum, so a perfect ordering scores 1. "Did we put them near the top?"
- **reciprocal rank**: 1 / the rank of the first relevant result (0 if none is in the top k). Its
  mean over queries is MRR. "How far down is the first good answer?"

Relevance is yes or no, so this is the binary form of nDCG.
"""

import math
from collections.abc import Sequence, Set
from dataclasses import dataclass
from statistics import fmean


@dataclass(frozen=True)
class Scores:
    """recall@k, nDCG@k and reciprocal rank (or their means, over several queries)."""

    recall: float
    ndcg: float
    reciprocal_rank: float


def score(ranking: Sequence[str], relevant: Set[str], k: int) -> Scores:
    """The three metrics for one query's `ranking`, best first, cut at `k` results."""
    if k < 1:
        raise ValueError(f"k must be at least 1; got {k}.")
    if not relevant:
        return Scores(recall=0, ndcg=0, reciprocal_rank=0)
    top = ranking[:k]
    # The ranks (from 1) of the relevant results in the top k.
    hits = [rank for rank, product_id in enumerate(top, start=1) if product_id in relevant]
    dcg = sum(_gain(rank) for rank in hits)
    ideal = sum(_gain(rank) for rank in range(1, min(len(relevant), k) + 1))
    return Scores(
        recall=len(hits) / len(relevant),
        ndcg=dcg / ideal,
        reciprocal_rank=1 / hits[0] if hits else 0,
    )


def average(scores: Sequence[Scores]) -> Scores:
    """The mean of each metric over queries; with no queries, all zero."""
    if not scores:
        return Scores(recall=0, ndcg=0, reciprocal_rank=0)
    return Scores(
        recall=fmean(s.recall for s in scores),
        ndcg=fmean(s.ndcg for s in scores),
        reciprocal_rank=fmean(s.reciprocal_rank for s in scores),
    )


def _gain(rank: int) -> float:
    return 1 / math.log2(rank + 1)

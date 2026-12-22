"""Reciprocal rank fusion (RRF): one ranking from several, using only the ranks.

Keyword search scores with BM25 (any positive size) and embedding search with cosine similarity
(-1 to 1). Those numbers aren't on one scale, so adding them would need a normalisation that shifts
with every query. RRF ignores the scores: a product earns 1 / (k + rank) from each ranking it
appears in, and the sums decide the order. A product near the top of either list scores well, and
one near the top of both scores best. k = 60 is the constant from the paper that introduced RRF
(Cormack, Clarke and Büttcher, 2009), and the default in Elasticsearch, OpenSearch and Azure AI
Search; it keeps the first few ranks from outweighing everything else.
"""

from collections.abc import Sequence

K = 60

# Sums are rounded before sorting, so equal sums added in a different order tie exactly.
_SCORE_DIGITS = 12


def rrf_scores(rankings: Sequence[Sequence[str]], k: int = K) -> dict[str, float]:
    """Each product's fused score: the sum of 1 / (k + rank) over the rankings it appears in."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        # `enumerate(..., start=1)` numbers the products from rank 1.
        for rank, product_id in enumerate(ranking, start=1):
            scores[product_id] = scores.get(product_id, 0.0) + 1 / (k + rank)
    return scores


def rrf(rankings: Sequence[Sequence[str]], k: int = K) -> tuple[str, ...]:
    """The fused ranking: highest score first, ties broken by product ID."""
    scores = {pid: round(score, _SCORE_DIGITS) for pid, score in rrf_scores(rankings, k).items()}
    return tuple(sorted(scores, key=lambda product_id: (-scores[product_id], product_id)))

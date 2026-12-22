"""Reranking: rescore the top results with a cross-encoder, then reorder them.

Keyword and embedding search score a listing without reading it next to the query: BM25 counts
shared words, and an embedding squeezes the listing into one vector before the query is known. A
cross-encoder reads the query and one listing together and scores how well that listing answers
that query. It is more accurate, but it runs once per listing per query, too slow for a whole
catalog. So the usual design retrieves broadly and reranks only the top few: here, the top 20.
"""

from collections.abc import Callable, Sequence
from typing import Protocol

TOP = 20

# Scores are rounded before sorting, so equal scores tie exactly and the tie goes to the ID.
_SCORE_DIGITS = 12


class Reranker(Protocol):
    """Anything that scores texts against a query: higher means a better match."""

    @property
    def model_name(self) -> str: ...

    def scores(self, query: str, texts: Sequence[str]) -> tuple[float, ...]: ...


def rerank_top(
    ranking: Sequence[str],
    query: str,
    text_of: Callable[[str], str],
    reranker: Reranker,
    top: int = TOP,
) -> tuple[str, ...]:
    """`ranking` with its first `top` products reordered by the reranker's scores.

    `text_of` gives a product's listing text. Products after the first `top` keep their order.
    """
    head = tuple(ranking[:top])
    scored = reranker.scores(query, [text_of(product_id) for product_id in head])
    scores = {pid: round(score, _SCORE_DIGITS) for pid, score in zip(head, scored, strict=True)}
    reordered = sorted(head, key=lambda product_id: (-scores[product_id], product_id))
    return (*reordered, *ranking[top:])

"""Scoring each search method on the retrieval queries, against relevance from the answer key.

Each method turns a query into a ranking of product IDs:

- `filters`: the query's requirements as a structured search of the feed as it is, the way
  `search_products` searches. Results come in ID order, since a filter doesn't rank.
- `keyword`: FTS5 and BM25 over the query's text.
- `embeddings`: cosine similarity of the query's embedding (only with an embedder).
- `hybrid`: keyword and embeddings fused by RRF (only with an embedder).
- `<method>+rerank`: a text method's top 20 rescored by the cross-encoder (only with a reranker).

Besides the usual metrics, each method gets recall on **hidden facts**: of the relevant products
whose feed hides or garbles a field the query requires (the answer key has a problem there), how
many it still found in the top k. Counted overall and by problem kind, it shows which kinds of
hidden fact each method can recover.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.retrieval.embeddings import Embedder, EmbeddingIndex
from feedgap.retrieval.fusion import rrf
from feedgap.retrieval.index import ProductIndex, QueryError
from feedgap.retrieval.metrics import Scores, average, score
from feedgap.retrieval.queries import RetrievalQuery
from feedgap.retrieval.rerank import Reranker, rerank_top
from feedgap.retrieval.truth import Truth
from feedgap.synth.plant import ProblemKind

# Every method the report can measure, in the order it prints them.
ALL_METHODS = (
    "filters",
    "keyword",
    "embeddings",
    "hybrid",
    "keyword+rerank",
    "embeddings+rerank",
    "hybrid+rerank",
)
# The name of the hidden-fact row that counts every problem kind together.
ALL_KINDS = "all"

Ranker = Callable[[RetrievalQuery], tuple[str, ...]]


@dataclass(frozen=True)
class HiddenRecall:
    """Of `total` relevant products with a hidden required fact of `kind`, `found` were in the
    top k. Pooled over all queries."""

    kind: str
    found: int
    total: int

    @property
    def recall(self) -> float | None:
        """found / total, or None when no relevant product has this kind of hidden fact."""
        return self.found / self.total if self.total else None


@dataclass(frozen=True)
class MethodResult:
    """One method's mean scores over the queries, and its recall on hidden facts: `all` first,
    then one row per problem kind."""

    method: str
    scores: Scores
    hidden: tuple[HiddenRecall, ...]


@dataclass(frozen=True)
class Evaluation:
    """The results of every method measured, and the names of those that weren't."""

    k: int
    query_count: int
    results: tuple[MethodResult, ...]
    not_measured: tuple[str, ...]


def evaluate(
    queries: Iterable[RetrievalQuery],
    products: Iterable[Product],
    truth: Truth,
    packs: Mapping[str, CategoryPack],
    *,
    k: int = 10,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
) -> Evaluation:
    """Score each method that the given models allow on `queries`, cutting rankings at `k`."""
    queries, products = tuple(queries), tuple(products)
    rankers = _rankers(products, packs, embedder, reranker)
    relevant = {query.id: frozenset(truth.relevant_ids(query)) for query in queries}
    results = tuple(
        _measure(method, rank, queries, relevant, truth, k) for method, rank in rankers.items()
    )
    return Evaluation(
        k=k,
        query_count=len(queries),
        results=results,
        not_measured=tuple(method for method in ALL_METHODS if method not in rankers),
    )


def _rankers(
    products: Sequence[Product],
    packs: Mapping[str, CategoryPack],
    embedder: Embedder | None,
    reranker: Reranker | None,
) -> dict[str, Ranker]:
    """A ranking function for each method the models allow, in report order."""
    index = ProductIndex.build(products, packs)

    def keyword(query: RetrievalQuery) -> tuple[str, ...]:
        try:
            return index.keyword_ids(query.text, query.category)
        except QueryError:  # a query with no words finds nothing
            return ()

    rankers: dict[str, Ranker] = {
        "filters": lambda query: index.filter_ids(query.category, query.requirements),
        "keyword": keyword,
    }
    if embedder is not None:
        vectors = EmbeddingIndex.build(products, embedder)

        def embeddings(query: RetrievalQuery) -> tuple[str, ...]:
            return vectors.ranked_ids(query.text, query.category)

        rankers["embeddings"] = embeddings
        rankers["hybrid"] = lambda query: rrf([keyword(query), embeddings(query)])
    if reranker is not None:
        # A copy of the items, since the loop adds to `rankers` while going through them.
        for method, rank in [item for item in rankers.items() if item[0] != "filters"]:
            rankers[f"{method}+rerank"] = _reranked(rank, index, reranker)
    return {method: rankers[method] for method in ALL_METHODS if method in rankers}


def _reranked(rank: Ranker, index: ProductIndex, reranker: Reranker) -> Ranker:
    # A function that returns a function: each call makes a new `reranked` that remembers its own
    # `rank`. A lambda written inside the loop above would see only the loop's last `rank`.
    def reranked(query: RetrievalQuery) -> tuple[str, ...]:
        return rerank_top(rank(query), query.text, index.listing_text, reranker)

    return reranked


def _measure(
    method: str,
    rank: Ranker,
    queries: Sequence[RetrievalQuery],
    relevant: Mapping[str, frozenset[str]],
    truth: Truth,
    k: int,
) -> MethodResult:
    per_query: list[Scores] = []
    found: dict[str, int] = {kind: 0 for kind in (ALL_KINDS, *ProblemKind)}
    total = dict(found)
    for query in queries:
        top = rank(query)
        per_query.append(score(top, relevant[query.id], k))
        in_top = set(top[:k])
        for product_id in relevant[query.id]:
            kinds = truth.hidden_kinds(product_id, query)
            if not kinds:
                continue
            # A product counts once overall, and once under each kind it has.
            for kind in (ALL_KINDS, *dict.fromkeys(kinds)):
                total[kind] += 1
                found[kind] += product_id in in_top
    return MethodResult(
        method=method,
        scores=average(per_query),
        hidden=tuple(HiddenRecall(kind, found[kind], total[kind]) for kind in found),
    )

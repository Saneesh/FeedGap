"""Text search: the one entry point that ranks products by their listing text.

With embeddings off it is keyword search (FTS5 and BM25). With an embedding index it is hybrid:
the keyword and embedding rankings fused by RRF, so a product found by either can rank. With a
reranker, the top 20 of either are then rescored by a cross-encoder. The result says which method
ranked it (`keyword`, `hybrid`, `keyword+rerank` or `hybrid+rerank`), so a trace shows what the
shopper's search actually did.
"""

from dataclasses import dataclass
from typing import Literal

from feedgap.retrieval.embeddings import EmbeddingIndex
from feedgap.retrieval.fusion import rrf
from feedgap.retrieval.index import ProductIndex
from feedgap.retrieval.rerank import Reranker, rerank_top

Method = Literal["keyword", "hybrid", "keyword+rerank", "hybrid+rerank"]


@dataclass(frozen=True)
class TextRanking:
    """Product IDs, best match first, and the method that ranked them."""

    method: Method
    product_ids: tuple[str, ...]


@dataclass(frozen=True)
class TextSearch:
    """Keyword search over `index`, made hybrid when `embeddings` is given, and reranked when a
    `reranker` is given."""

    index: ProductIndex
    embeddings: EmbeddingIndex | None = None
    reranker: Reranker | None = None

    def search(self, query: str, category: str | None = None) -> TextRanking:
        """Rank products for `query`. A query with no words raises `QueryError`."""
        keyword = self.index.keyword_ids(query, category)
        if self.embeddings is None:
            base: Method = "keyword"
            ranking = keyword
        else:
            base = "hybrid"
            ranking = rrf([keyword, self.embeddings.ranked_ids(query, category)])
        if self.reranker is None:
            return TextRanking(method=base, product_ids=ranking)
        reranked = rerank_top(ranking, query, self.index.listing_text, self.reranker)
        method: Method = "keyword+rerank" if base == "keyword" else "hybrid+rerank"
        return TextRanking(method=method, product_ids=reranked)

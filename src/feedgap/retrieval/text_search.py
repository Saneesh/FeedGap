"""Text search: the one entry point that ranks products by their listing text.

With embeddings off it is keyword search (FTS5 and BM25). With an embedding index it is hybrid:
the keyword and embedding rankings fused by RRF, so a product found by either can rank. The result
says which method ranked it, so a trace shows what the shopper's search actually did.
"""

from dataclasses import dataclass
from typing import Literal

from feedgap.retrieval.embeddings import EmbeddingIndex
from feedgap.retrieval.fusion import rrf
from feedgap.retrieval.index import ProductIndex

Method = Literal["keyword", "hybrid"]


@dataclass(frozen=True)
class TextRanking:
    """Product IDs, best match first, and the method that ranked them."""

    method: Method
    product_ids: tuple[str, ...]


@dataclass(frozen=True)
class TextSearch:
    """Keyword search over `index`, made hybrid when `embeddings` is given."""

    index: ProductIndex
    embeddings: EmbeddingIndex | None = None

    def search(self, query: str, category: str | None = None) -> TextRanking:
        """Rank products for `query`. A query with no words raises `QueryError`."""
        keyword = self.index.keyword_ids(query, category)
        if self.embeddings is None:
            return TextRanking(method="keyword", product_ids=keyword)
        meaning = self.embeddings.ranked_ids(query, category)
        return TextRanking(method="hybrid", product_ids=rrf([keyword, meaning]))

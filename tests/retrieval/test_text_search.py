"""Tests for text search: keyword only with embeddings off, RRF-fused with them on."""

import pytest
from fake_models import FakeEmbedder  # a sibling module in this test folder

from feedgap.catalog.product import Product
from feedgap.packs.pack import load_packs
from feedgap.retrieval.embeddings import EmbeddingIndex
from feedgap.retrieval.fusion import rrf
from feedgap.retrieval.index import ProductIndex, QueryError
from feedgap.retrieval.text_search import TextSearch

PRODUCTS = (
    Product(product_id="DW-001", category="dishwasher", title="Calm", description="Quiet."),
    Product(product_id="DW-002", category="dishwasher", title="Hush", description="Silent."),
    Product(product_id="DW-003", category="dishwasher", title="Roar", description="Quiet-ish."),
    Product(product_id="RF-001", category="refrigerator", title="Cool", description="Quiet."),
)
# "Silent" shares no word with "quiet", but the fake embedder puts it right next to the query.
VECTORS = {
    "quiet": (1.0, 0.0),
    "Hush": (1.0, 0.0),
    "Calm": (0.7, 0.7),
    "Roar": (0.0, 1.0),
    "Cool": (1.0, 0.0),
}


@pytest.fixture
def index() -> ProductIndex:
    return ProductIndex.build(PRODUCTS, load_packs())


def test_with_embeddings_off_the_ranking_is_the_keyword_ranking(index: ProductIndex) -> None:
    result = TextSearch(index).search("quiet", "dishwasher")

    assert result.method == "keyword"
    assert result.product_ids == index.keyword_ids("quiet", "dishwasher")


def test_with_embeddings_on_keyword_and_embedding_rankings_are_fused(index: ProductIndex) -> None:
    embeddings = EmbeddingIndex.build(PRODUCTS, FakeEmbedder(VECTORS))

    result = TextSearch(index, embeddings).search("quiet", "dishwasher")

    assert result.method == "hybrid"
    expected = rrf(
        [index.keyword_ids("quiet", "dishwasher"), embeddings.ranked_ids("quiet", "dishwasher")]
    )
    assert result.product_ids == expected
    # Found only by meaning: "Silent." has no keyword match.
    assert "DW-002" in result.product_ids
    assert "DW-002" not in index.keyword_ids("quiet", "dishwasher")


def test_hybrid_stays_within_the_category(index: ProductIndex) -> None:
    embeddings = EmbeddingIndex.build(PRODUCTS, FakeEmbedder(VECTORS))

    result = TextSearch(index, embeddings).search("quiet", "dishwasher")

    assert "RF-001" not in result.product_ids


@pytest.mark.parametrize("hybrid", [False, True])
def test_a_query_with_no_words_is_rejected_either_way(index: ProductIndex, hybrid: bool) -> None:
    embeddings = EmbeddingIndex.build(PRODUCTS, FakeEmbedder(VECTORS)) if hybrid else None

    with pytest.raises(QueryError):
        TextSearch(index, embeddings).search("?!", "dishwasher")

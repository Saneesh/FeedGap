"""Tests for ranking products by the cosine similarity of their embeddings to a query."""

from fake_models import FakeEmbedder  # a sibling module in this test folder

from feedgap.catalog.product import Product
from feedgap.retrieval.embeddings import EmbeddingIndex, listing_text


def _product(product_id: str, title: str, category: str = "dishwasher") -> Product:
    return Product(product_id=product_id, category=category, title=title)


PRODUCTS = (
    _product("DW-003", "Alpha"),
    _product("DW-001", "Beta"),
    _product("DW-004", "Gamma"),
    _product("DW-002", "Delta"),
    _product("RF-001", "Epsilon", "refrigerator"),
)
VECTORS = {
    "query": (1.0, 0.0),
    "Alpha": (0.6, 0.8),  # cosine 0.6
    "Beta": (0.9, 0.1),  # cosine about 0.99
    "Gamma": (0.0, 1.0),  # cosine 0
    "Delta": (1.8, 0.2),  # Beta doubled: the same direction, so the same cosine
    "Epsilon": (1.0, 0.0),
}


def _index(embedder: FakeEmbedder) -> EmbeddingIndex:
    return EmbeddingIndex.build(PRODUCTS, embedder)


def test_products_are_ranked_by_cosine_similarity() -> None:
    ranked = _index(FakeEmbedder(VECTORS)).ranked_ids("query", "dishwasher")

    assert ranked == ("DW-001", "DW-002", "DW-003", "DW-004")


def test_a_vector_and_its_double_tie_and_go_by_product_id() -> None:
    ranked = _index(FakeEmbedder(VECTORS)).ranked_ids("query", "dishwasher")

    # Beta (DW-001) and Delta (DW-002) point the same way; the lower ID comes first.
    assert ranked[:2] == ("DW-001", "DW-002")


def test_category_limits_the_ranking() -> None:
    index = _index(FakeEmbedder(VECTORS))

    assert index.ranked_ids("query", "refrigerator") == ("RF-001",)
    assert len(index.ranked_ids("query")) == len(PRODUCTS)


def test_listings_are_embedded_once_and_each_query_once() -> None:
    embedder = FakeEmbedder(VECTORS)
    index = _index(embedder)

    for query in ("query one", "query two", "query three"):
        index.ranked_ids(query, "dishwasher")

    assert sorted(embedder.passages) == sorted(listing_text(product) for product in PRODUCTS)
    assert embedder.queries == ["query one", "query two", "query three"]


def test_listing_text_joins_title_bullets_and_description() -> None:
    product = Product(
        product_id="DW-009",
        category="dishwasher",
        title="Calm Dishwasher",
        bullets=("Half load option", "Child lock"),
        description="Whisper-quiet.",
    )

    assert listing_text(product) == "Calm Dishwasher\nHalf load option\nChild lock\nWhisper-quiet."

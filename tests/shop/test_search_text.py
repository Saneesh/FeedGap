"""Tests for the `search_text` tool: products ranked by listing text, not attributes."""

from collections.abc import Sequence

import pytest

from feedgap.retrieval.embeddings import EmbeddingIndex
from feedgap.retrieval.text_search import TextSearch
from feedgap.shop.tools import search_products, search_text
from feedgap.shop.view import FeedView


def _ids(result: dict[str, object]) -> list[str]:
    products = result["products"]
    assert isinstance(products, list)
    return [product["product_id"] for product in products]  # type: ignore[index]


def test_words_from_the_request_rank_dishwashers_best_first(view: FeedView) -> None:
    result = search_text(view, "quiet slimline", "dishwasher", limit=5)

    assert result["method"] == "keyword"
    assert _ids(result)[0] == "DW-008"  # "Quiet: 44 dB" and "A slimline dishwasher."
    assert len(_ids(result)) <= 5
    first = result["products"][0]  # type: ignore[index]
    assert first == {
        "product_id": "DW-008",
        "category": "dishwasher",
        "title": "Dishwasher DW-008",
    }


def test_text_search_can_find_a_product_whose_attribute_is_empty(view: FeedView) -> None:
    # DW-004 states its width only in the description; its width attribute is empty.
    narrow = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}

    assert "DW-004" in _ids(search_text(view, "compact", "dishwasher"))
    assert "DW-004" not in _ids(search_products(view, "dishwasher", [narrow]))


def test_limit_caps_the_results(view: FeedView) -> None:
    assert len(_ids(search_text(view, "dishwasher", limit=2))) == 2


def test_without_a_category_every_category_is_searched(view: FeedView) -> None:
    assert "RF-001" in _ids(search_text(view, "fridge"))


def test_no_match_is_an_empty_list_not_an_error(view: FeedView) -> None:
    result = search_text(view, "xylophone", "dishwasher")

    assert result == {
        "query": "xylophone",
        "category": "dishwasher",
        "method": "keyword",
        "products": [],
    }


class _SameVector:
    """An embedder that gives every text the same vector: enough to make a search hybrid."""

    model_name = "test/same-vector"

    def embed_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        return tuple((1.0, 0.0) for _ in texts)

    def embed_query(self, text: str) -> tuple[float, ...]:
        return (1.0, 0.0)


def test_the_method_comes_from_the_text_search(view: FeedView) -> None:
    embeddings = EmbeddingIndex.build(view.products.values(), _SameVector())

    result = search_text(view, "quiet", "dishwasher", TextSearch(view.index, embeddings))

    assert result["method"] == "hybrid"


@pytest.mark.parametrize(
    ("query", "category", "limit", "named"),
    [
        ("?!", "dishwasher", 10, "no words"),
        ("quiet", "toaster", 10, "toaster"),
        ("quiet", "dishwasher", 26, "limit"),
        ("quiet", "dishwasher", 0, "limit"),
    ],
)
def test_invalid_searches_are_error_results(
    view: FeedView, query: str, category: str, limit: int, named: str
) -> None:
    result = search_text(view, query, category, limit=limit)

    assert set(result) == {"error"}
    assert named in str(result["error"])


def test_an_unknown_category_lists_the_known_ones(view: FeedView) -> None:
    error = str(search_text(view, "quiet", "toaster")["error"])

    assert "dishwasher" in error
    assert "refrigerator" in error

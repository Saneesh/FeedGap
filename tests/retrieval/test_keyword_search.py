"""Tests for keyword search: FTS5 over title, bullets and description, ranked by BM25."""

import pytest

from feedgap.catalog.product import Product
from feedgap.packs.pack import load_packs
from feedgap.retrieval.index import ProductIndex, QueryError


def _product(product_id: str, category: str, **text: object) -> Product:
    return Product.model_validate(
        {"product_id": product_id, "category": category, "title": f"Appliance {product_id}"} | text
    )


@pytest.fixture
def index() -> ProductIndex:
    products = (
        _product("DW-002", "dishwasher", description="A dishwasher for the family kitchen."),
        _product("DW-001", "dishwasher", description="A dishwasher that is quiet at night."),
        _product("DW-003", "dishwasher", bullets=("Place settings: 12", "Half load option")),
        # Two listings with the same text score the same.
        _product("DW-005", "dishwasher", title="Slimline unit"),
        _product("DW-004", "dishwasher", title="Slimline unit"),
        _product("RF-001", "refrigerator", description="A quiet fridge freezer."),
    )
    return ProductIndex.build(products, load_packs())


def test_word_in_the_description_only_ranks_first(index: ProductIndex) -> None:
    assert index.keyword_ids("quiet dishwasher", "dishwasher")[0] == "DW-001"


def test_plural_matches_singular(index: ProductIndex) -> None:
    assert index.keyword_ids("setting", "dishwasher") == ("DW-003",)


def test_title_and_bullets_are_searched(index: ProductIndex) -> None:
    assert "DW-003" in index.keyword_ids("half load", "dishwasher")
    assert "DW-004" in index.keyword_ids("slimline", "dishwasher")


def test_equal_scores_are_ordered_by_product_id(index: ProductIndex) -> None:
    assert index.keyword_ids("slimline", "dishwasher") == ("DW-004", "DW-005")


def test_category_limits_the_results(index: ProductIndex) -> None:
    assert index.keyword_ids("quiet", "refrigerator") == ("RF-001",)


def test_without_a_category_every_category_is_searched(index: ProductIndex) -> None:
    assert set(index.keyword_ids("quiet")) == {"DW-001", "RF-001"}


def test_search_syntax_in_the_query_is_searched_as_words(index: ProductIndex) -> None:
    # Quotes, AND, brackets and * mean something to FTS5; here they must be plain words.
    tricky = index.keyword_ids('"slimline" AND (family)*', "dishwasher")

    assert tricky == index.keyword_ids("slimline and family", "dishwasher")
    assert set(tricky) == {"DW-002", "DW-004", "DW-005"}


def test_a_query_with_no_words_is_rejected(index: ProductIndex) -> None:
    with pytest.raises(QueryError, match="no words"):
        index.keyword_ids("?!")


def test_a_word_no_listing_contains_gives_no_results(index: ProductIndex) -> None:
    assert index.keyword_ids("xylophone", "dishwasher") == ()

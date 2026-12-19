"""Tests for the `search_products` tool."""

import json

import pytest

from feedgap.shop.tools import search_products
from feedgap.shop.view import FeedView

NARROW = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}


def _ids(result: dict[str, object]) -> list[str]:
    products = result["products"]
    assert isinstance(products, list)
    return [product["product_id"] for product in products]  # type: ignore[index]


def test_max_width_returns_exactly_the_usable_widths_at_most_45cm(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [NARROW])

    assert _ids(result) == ["DW-001", "DW-003", "DW-008"]
    assert result["matched"] == 3


def test_results_show_the_filtered_value_with_its_unit(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [NARROW])

    first = result["products"][0]  # type: ignore[index]
    assert first == {"product_id": "DW-001", "title": "Dishwasher DW-001", "width": "44.5 cm"}


def test_filter_in_millimetres_gives_the_same_results(view: FeedView) -> None:
    in_mm = {**NARROW, "value": 450, "unit": "mm"}

    assert search_products(view, "dishwasher", [in_mm]) == search_products(
        view, "dishwasher", [NARROW]
    )


def test_min_and_equals_filters(view: FeedView) -> None:
    wide = {"field": "width", "operator": "min", "value": 45.5, "unit": "cm"}
    exact = {"field": "width", "operator": "equals", "value": 45, "unit": "cm"}

    assert _ids(search_products(view, "dishwasher", [wide])) == ["DW-002", "DW-005"]
    assert _ids(search_products(view, "dishwasher", [exact])) == ["DW-003"]


def test_every_filter_must_match(view: FeedView) -> None:
    quiet = {"field": "noise", "operator": "max", "value": 43, "unit": "dB"}

    assert search_products(view, "dishwasher", [NARROW, quiet])["matched"] == 0


def test_limit_caps_the_results_but_not_the_count(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [NARROW], limit=2)

    assert _ids(result) == ["DW-001", "DW-003"]
    assert result["matched"] == 3


@pytest.mark.parametrize("limit", [0, 26])
def test_limit_out_of_range_is_an_error(view: FeedView, limit: int) -> None:
    assert "error" in search_products(view, "dishwasher", [NARROW], limit=limit)


def test_empty_implausible_and_wrong_unit_widths_never_match(view: FeedView) -> None:
    # DW-004 states W450 only in its description, DW-006 says 4.5 cm, DW-007 says 44 kg.
    anything = {"field": "width", "operator": "min", "value": 0, "unit": "cm"}

    ids = _ids(search_products(view, "dishwasher", [anything]))

    assert not {"DW-004", "DW-006", "DW-007"} & set(ids)


def test_result_never_mentions_left_out_products(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [NARROW])

    assert set(result) == {"category", "matched", "products"}
    text = json.dumps(result)
    for left_out in ("DW-004", "DW-006", "DW-007"):
        assert left_out not in text


def test_filter_on_unknown_field_is_an_error(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [{**NARROW, "field": "colour"}])

    assert "'colour'" in str(result["error"])


def test_filter_with_unit_of_wrong_kind_is_an_error(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [{**NARROW, "unit": "kg"}])

    assert "'kg'" in str(result["error"])
    assert "'width'" in str(result["error"])


def test_filter_with_unknown_operator_is_an_error(view: FeedView) -> None:
    result = search_products(view, "dishwasher", [{**NARROW, "operator": "below"}])

    assert "'max', 'min' or 'equals'" in str(result["error"])


def test_search_in_unknown_category_is_an_error(view: FeedView) -> None:
    assert "'toaster'" in str(search_products(view, "toaster", [NARROW])["error"])

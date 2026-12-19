"""Tests for the feed view and the `list_fields` tool."""

from feedgap.shop.tools import list_fields
from feedgap.shop.view import FeedView


def test_view_lists_a_category_sorted_by_id(view: FeedView) -> None:
    ids = [product.product_id for product in view.in_category("dishwasher")]

    assert ids == sorted(ids)
    assert "RF-001" not in ids
    assert len(ids) == 8


def test_view_finds_a_product_by_id(view: FeedView) -> None:
    assert view.products["RF-001"].category == "refrigerator"


def test_list_fields_gives_unit_kind_and_range(view: FeedView) -> None:
    result = list_fields(view, "dishwasher")

    assert result["category"] == "dishwasher"
    fields = result["fields"]
    assert isinstance(fields, list)
    assert {"name": "width", "kind": "length", "unit": "cm", "min": 40, "max": 65} in fields
    assert len(fields) == 5


def test_list_fields_of_unknown_category_names_the_known_ones(view: FeedView) -> None:
    result = list_fields(view, "toaster")

    error = result["error"]
    assert isinstance(error, str)
    assert "'toaster'" in error
    assert "dishwasher, refrigerator, washing_machine" in error

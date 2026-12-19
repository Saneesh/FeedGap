"""Tests for the `get_product` tool."""

import json

from feedgap.shop.tools import get_product
from feedgap.shop.view import FeedView


def test_get_product_returns_the_listing(view: FeedView) -> None:
    result = get_product(view, "DW-008")

    assert result["product_id"] == "DW-008"
    assert result["category"] == "dishwasher"
    assert result["title"] == "Dishwasher DW-008"
    assert result["bullets"] == ["Quiet: 44 dB", "Fits a 45 cm gap"]
    assert result["description"] == "A slimline dishwasher."
    assert result["attributes"] == {"width": "42 cm", "noise": "44 dB"}


def test_get_product_says_images_exist_but_cannot_be_viewed(view: FeedView) -> None:
    result = get_product(view, "DW-008")

    assert result["images"] == "1 image (not viewable)"
    assert "DW-008-spec.png" not in json.dumps(result)


def test_product_without_images_says_so(view: FeedView) -> None:
    assert get_product(view, "DW-001")["images"] == "no images"


def test_empty_attribute_is_shown_as_null(view: FeedView) -> None:
    result = get_product(view, "DW-004")

    assert result["attributes"] == {"width": None, "noise": "44 dB"}
    assert "W450" in str(result["description"])


def test_unknown_product_is_an_error(view: FeedView) -> None:
    result = get_product(view, "DW-999")

    assert "'DW-999'" in str(result["error"])

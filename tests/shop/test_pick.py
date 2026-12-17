"""Tests for the shopper's final answer and its check against the feed."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from feedgap.catalog.product import Product
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick, pick_problem

MISSION = Mission(
    id="narrow-dishwasher",
    category="dishwasher",
    request="A dishwasher no wider than 45 cm.",
    requirements=(Filter(field="width", operator="max", value=Decimal(45), unit="cm"),),
)

PRODUCTS = {
    product.product_id: product
    for product in (
        Product(product_id="DW-001", category="dishwasher", title="Slim dishwasher"),
        Product(product_id="RF-002", category="refrigerator", title="Fridge freezer"),
    )
}


def _pick(product_id: str | None) -> Pick:
    return Pick(product_id=product_id, confirmed=("width at most 45 cm",), reasons="It fits.")


def test_pick_of_a_product_in_the_mission_category_is_accepted() -> None:
    assert pick_problem(_pick("DW-001"), MISSION, PRODUCTS) is None


def test_pick_of_an_unknown_product_names_it() -> None:
    problem = pick_problem(_pick("DW-999"), MISSION, PRODUCTS)

    assert problem is not None
    assert "'DW-999'" in problem


def test_pick_of_a_product_in_another_category_names_it() -> None:
    problem = pick_problem(_pick("RF-002"), MISSION, PRODUCTS)

    assert problem is not None
    assert "'RF-002'" in problem
    assert "dishwasher" in problem


def test_pick_with_no_product_is_accepted() -> None:
    pick = Pick(unconfirmed=("width at most 45 cm",), reasons="No listing states a width.")

    assert pick_problem(pick, MISSION, PRODUCTS) is None
    assert pick.product_id is None


def test_pick_without_reasons_fails_validation() -> None:
    with pytest.raises(ValidationError, match="reasons"):
        Pick.model_validate({"product_id": "DW-001"})


def test_pick_with_blank_reasons_fails_validation() -> None:
    with pytest.raises(ValidationError, match="reasons"):
        Pick(product_id="DW-001", reasons="")

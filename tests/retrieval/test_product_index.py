"""Tests for the product index: attributes in pack units, rejected values empty, SQL filters."""

from decimal import Decimal

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.retrieval.index import ProductIndex
from feedgap.shop.filters import Filter


def _dishwasher(product_id: str, width: Attribute) -> Product:
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        attributes={"width": width},
    )


@pytest.fixture
def index() -> ProductIndex:
    products = (
        _dishwasher("DW-003", Attribute(value=Decimal(45), unit="cm")),
        _dishwasher("DW-001", Attribute(value=Decimal(450), unit="mm")),
        # 4.5 cm is below the pack's plausible 40-65 cm.
        _dishwasher("DW-002", Attribute(value=Decimal("4.5"), unit="cm")),
        _dishwasher("DW-004", Attribute()),
        _dishwasher("DW-005", Attribute(value=Decimal(44), unit="kg")),
        _dishwasher("DW-006", Attribute(value=Decimal(60), unit="cm")),
        Product(product_id="RF-001", category="refrigerator", title="Fridge freezer"),
    )
    return ProductIndex.build(products, load_packs())


def test_value_in_another_unit_is_stored_in_the_pack_unit(index: ProductIndex) -> None:
    assert index.value("DW-001", "width") == 45.0


@pytest.mark.parametrize("product_id", ["DW-002", "DW-004", "DW-005"])
def test_implausible_empty_and_unusable_values_are_stored_empty(
    index: ProductIndex, product_id: str
) -> None:
    assert index.value(product_id, "width") is None


def test_each_product_is_stored_with_its_category_and_title(index: ProductIndex) -> None:
    assert index.listing("RF-001") == ("refrigerator", "Fridge freezer")
    assert index.listing("DW-003") == ("dishwasher", "Dishwasher DW-003")


def test_filter_returns_the_matching_ids_sorted_by_id(index: ProductIndex) -> None:
    narrow = Filter(field="width", operator="max", value=Decimal(45), unit="cm")

    assert index.filter_ids("dishwasher", [narrow]) == ("DW-001", "DW-003")


def test_filter_target_in_another_unit(index: ProductIndex) -> None:
    wide = Filter(field="width", operator="min", value=Decimal(451), unit="mm")
    exact = Filter(field="width", operator="equals", value=Decimal("0.45"), unit="m")

    assert index.filter_ids("dishwasher", [wide]) == ("DW-006",)
    assert index.filter_ids("dishwasher", [exact]) == ("DW-001", "DW-003")


def test_every_filter_must_match(index: ProductIndex) -> None:
    filters = [
        Filter(field="width", operator="min", value=Decimal(45), unit="cm"),
        Filter(field="width", operator="max", value=Decimal(50), unit="cm"),
    ]

    assert index.filter_ids("dishwasher", filters) == ("DW-001", "DW-003")


def test_no_filters_return_the_whole_category(index: ProductIndex) -> None:
    assert index.filter_ids("refrigerator", []) == ("RF-001",)

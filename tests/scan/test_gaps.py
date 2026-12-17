from decimal import Decimal

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.scan.gaps import Gap, GapKind, scan_feed_gaps, scan_gaps

PACKS = load_packs()

CLEAN_DISHWASHER = {
    "width": Attribute(value=Decimal("60"), unit="cm"),
    "height": Attribute(value=Decimal("85"), unit="cm"),
    "depth": Attribute(value=Decimal("60"), unit="cm"),
    "place_settings": Attribute(value=Decimal("12"), unit="pcs"),
    "noise": Attribute(value=Decimal("44"), unit="dB"),
}


def dishwasher(**changes: Attribute) -> Product:
    return Product(
        product_id="DW-001",
        category="dishwasher",
        title="Dishwasher",
        attributes=CLEAN_DISHWASHER | changes,
    )


def only_gap(product: Product) -> Gap:
    (gap,) = scan_gaps(product, PACKS[product.category])
    return gap


def test_clean_product_has_no_gaps() -> None:
    assert scan_gaps(dishwasher(), PACKS["dishwasher"]) == ()


def test_empty_value_is_missing() -> None:
    gap = only_gap(dishwasher(width=Attribute()))

    assert (gap.product_id, gap.field, gap.kind) == ("DW-001", "width", GapKind.MISSING)


def test_field_absent_from_attributes_is_missing() -> None:
    attributes = {name: value for name, value in CLEAN_DISHWASHER.items() if name != "noise"}
    product = Product(product_id="DW-002", category="dishwasher", title="D", attributes=attributes)

    assert only_gap(product).kind is GapKind.MISSING


def test_unit_of_wrong_kind_is_invalid_and_named() -> None:
    product = Product(
        product_id="RF-001",
        category="refrigerator",
        title="Fridge",
        attributes={
            "width": Attribute(value=Decimal("60"), unit="cm"),
            "height": Attribute(value=Decimal("180"), unit="kg"),
            "depth": Attribute(value=Decimal("65"), unit="cm"),
            "total_capacity": Attribute(value=Decimal("300"), unit="l"),
            "noise": Attribute(value=Decimal("38"), unit="dB"),
        },
    )

    gap = only_gap(product)

    assert (gap.field, gap.kind) == ("height", GapKind.INVALID_UNIT)
    assert "kg" in gap.detail


@pytest.mark.parametrize("unit", [None, "", "furlong"])
def test_empty_or_unknown_unit_is_invalid(unit: str | None) -> None:
    gap = only_gap(dishwasher(width=Attribute(value=Decimal("60"), unit=unit)))

    assert gap.kind is GapKind.INVALID_UNIT


def test_value_outside_range_is_implausible_with_value_and_range() -> None:
    gap = only_gap(dishwasher(width=Attribute(value=Decimal("600"), unit="cm")))

    assert gap.kind is GapKind.IMPLAUSIBLE
    assert "600 cm" in gap.detail
    assert "40" in gap.detail
    assert "65" in gap.detail


def test_value_in_another_unit_inside_range_is_fine() -> None:
    assert (
        scan_gaps(dishwasher(width=Attribute(value=Decimal("600"), unit="mm")), PACKS["dishwasher"])
        == ()
    )


def test_range_edges_are_plausible() -> None:
    edges = dishwasher(
        width=Attribute(value=Decimal("40"), unit="cm"),
        height=Attribute(value=Decimal("900"), unit="mm"),
    )

    assert scan_gaps(edges, PACKS["dishwasher"]) == ()


def test_a_field_gets_at_most_one_gap() -> None:
    gap = only_gap(dishwasher(width=Attribute(value=None, unit="furlong")))

    assert gap.kind is GapKind.MISSING


def test_gaps_follow_pack_field_order() -> None:
    product = dishwasher(noise=Attribute(), width=Attribute())

    assert [gap.field for gap in scan_gaps(product, PACKS["dishwasher"])] == ["width", "noise"]


def test_feed_scan_covers_every_product_in_id_order() -> None:
    second = dishwasher(width=Attribute()).model_copy(update={"product_id": "DW-002"})
    first = dishwasher(height=Attribute())

    gaps = scan_feed_gaps((second, first), PACKS)

    assert [(gap.product_id, gap.field) for gap in gaps] == [
        ("DW-001", "height"),
        ("DW-002", "width"),
    ]

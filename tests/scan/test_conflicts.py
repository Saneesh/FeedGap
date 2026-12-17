from decimal import Decimal

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.scan.conflicts import ListingSource, check_conflicts, check_feed_conflicts

PACKS = load_packs()
DISHWASHER = PACKS["dishwasher"]


def dishwasher(
    title: str = "Nordvik Calm Dishwasher",
    description: str = "",
    bullets: tuple[str, ...] = (),
    **attributes: Attribute,
) -> Product:
    return Product(
        product_id="DW-001",
        category="dishwasher",
        title=title,
        description=description,
        bullets=bullets,
        attributes=attributes,
    )


def cm(value: str) -> Attribute:
    return Attribute(value=Decimal(value), unit="cm")


def test_title_against_bullets_gives_one_conflict_listing_both() -> None:
    product = dishwasher(
        title="Nordvik Calm Dishwasher, Height 86 cm", bullets=("Height: 96 cm", "Child lock")
    )

    (conflict,) = check_conflicts(product, DISHWASHER)

    assert (conflict.product_id, conflict.field, conflict.unit) == ("DW-001", "height", "cm")
    assert conflict.values == (
        (ListingSource.TITLE, Decimal(86)),
        (ListingSource.BULLETS, Decimal(96)),
    )


def test_attribute_counts_as_a_source() -> None:
    product = dishwasher(title="Dishwasher, Height 86 cm", height=cm("89"))

    (conflict,) = check_conflicts(product, DISHWASHER)

    assert conflict.values == (
        (ListingSource.TITLE, Decimal(86)),
        (ListingSource.ATTRIBUTE, Decimal(89)),
    )


def test_equal_values_in_different_units_do_not_conflict() -> None:
    product = dishwasher(description="Width 600 mm.", width=cm("60"))

    assert check_conflicts(product, DISHWASHER) == ()


def test_difference_of_point_nine_percent_is_tolerated() -> None:
    product = dishwasher(description="Width 60.5 cm.", width=cm("61.0445"))

    assert check_conflicts(product, DISHWASHER) == ()


def test_difference_of_one_point_one_percent_conflicts() -> None:
    product = dishwasher(description="Width 60 cm.", width=cm("60.66"))

    assert len(check_conflicts(product, DISHWASHER)) == 1


def test_empty_attribute_is_not_a_source() -> None:
    product = dishwasher(description="Width 60 cm.", width=Attribute())

    assert check_conflicts(product, DISHWASHER) == ()


def test_implausible_attribute_is_not_a_source() -> None:
    product = dishwasher(description="Width 60 cm.", width=cm("600"))

    assert check_conflicts(product, DISHWASHER) == ()


def test_attribute_with_unusable_unit_is_not_a_source() -> None:
    product = dishwasher(
        description="Width 60 cm.", width=Attribute(value=Decimal("90"), unit="kg")
    )

    assert check_conflicts(product, DISHWASHER) == ()


def test_one_source_stating_two_values_conflicts_with_itself() -> None:
    product = dishwasher(description="Dimensions: Width 45 cm. It fits a W600×D600mm space.")

    (conflict,) = check_conflicts(product, DISHWASHER)

    assert conflict.values == (
        (ListingSource.DESCRIPTION, Decimal(45)),
        (ListingSource.DESCRIPTION, Decimal(60)),
    )


def test_agreeing_sources_do_not_conflict() -> None:
    product = dishwasher(
        title="Dishwasher, Noise 44 dB",
        bullets=("Noise: 44 dB",),
        description="Noise 44 dB.",
        noise=Attribute(value=Decimal(44), unit="dB"),
    )

    assert check_conflicts(product, DISHWASHER) == ()


def test_conflicts_follow_pack_field_order_across_the_feed() -> None:
    first = dishwasher(
        title="D, Noise 40 dB", bullets=("Noise: 50 dB", "Width: 45 cm"), width=cm("60")
    )
    second = first.model_copy(update={"product_id": "DW-000"})

    conflicts = check_feed_conflicts((first, second), PACKS)

    assert [(c.product_id, c.field) for c in conflicts] == [
        ("DW-000", "width"),
        ("DW-000", "noise"),
        ("DW-001", "width"),
        ("DW-001", "noise"),
    ]

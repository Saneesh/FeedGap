from decimal import Decimal

from feedgap.fix.claim import Claim
from feedgap.fix.evidence import unit_reason
from feedgap.packs.pack import load_packs

WIDTH = load_packs()["dishwasher"].field("width")


def claim(value: str, unit: str) -> Claim:
    return Claim(value=Decimal(value), unit=unit, source="description", quote="")


def test_a_unit_of_the_fields_kind_in_range_passes() -> None:
    assert unit_reason(claim("60", "cm"), WIDTH) is None


def test_mm_converts_to_the_packs_cm() -> None:
    assert unit_reason(claim("600", "mm"), WIDTH) is None


def test_a_unit_of_another_kind_fails() -> None:
    assert unit_reason(claim("60", "kg"), WIDTH) == "'kg' is a mass, not a length."


def test_an_unknown_unit_fails() -> None:
    assert unit_reason(claim("60", "inch"), WIDTH) == "'inch' isn't a unit FeedGap knows."


def test_a_value_outside_the_range_fails_naming_it() -> None:
    reason = unit_reason(claim("6000", "mm"), WIDTH)

    assert reason == "6000 mm is 600 cm, outside the plausible width range 40-65 cm."


def test_a_value_already_in_the_packs_unit_outside_the_range() -> None:
    assert unit_reason(claim("85", "cm"), WIDTH) == (
        "85 cm is outside the plausible width range 40-65 cm."
    )

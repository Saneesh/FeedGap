from decimal import Decimal

import pytest

from feedgap.packs.units import Kind, UnitError, convert, kind_of


@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        ("600", "mm", "cm", "60"),
        ("2", "l", "ml", "2000"),
        ("1.5", "kg", "g", "1500"),
        ("1.2", "m", "cm", "120"),
        ("85.5", "cm", "cm", "85.5"),
    ],
)
def test_converts_within_a_kind(value: str, source: str, target: str, expected: str) -> None:
    assert convert(Decimal(value), source, target) == Decimal(expected)


def test_unknown_unit_is_refused() -> None:
    with pytest.raises(UnitError, match="furlong"):
        convert(Decimal(1), "furlong", "cm")


def test_kind_mismatch_is_refused_naming_both_units() -> None:
    with pytest.raises(UnitError, match="kg") as error:
        convert(Decimal(1), "kg", "cm")
    assert "cm" in str(error.value)


@pytest.mark.parametrize(
    ("unit", "kind"),
    [
        ("mm", Kind.LENGTH),
        ("kg", Kind.MASS),
        ("l", Kind.VOLUME),
        ("rpm", Kind.SPEED),
        ("dB", Kind.SOUND),
        ("pcs", Kind.COUNT),
    ],
)
def test_kind_of_known_units(unit: str, kind: Kind) -> None:
    assert kind_of(unit) is kind


def test_kind_of_unknown_unit_is_none() -> None:
    assert kind_of("furlong") is None

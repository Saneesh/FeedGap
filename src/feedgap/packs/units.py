"""Units of measure and conversion between units of the same kind."""

from decimal import Decimal
from enum import StrEnum


class Kind(StrEnum):
    """What a unit measures. Values convert only between units of the same kind."""

    LENGTH = "length"
    MASS = "mass"
    VOLUME = "volume"
    SPEED = "speed"
    SOUND = "sound"
    COUNT = "count"


class UnitError(ValueError):
    """Raised when a value can't be converted: an unknown unit, or units of different kinds."""


# Each unit's kind and its factor to the kind's base unit (mm, g, ml, rpm, dB, pcs).
_UNITS: dict[str, tuple[Kind, Decimal]] = {
    "mm": (Kind.LENGTH, Decimal(1)),
    "cm": (Kind.LENGTH, Decimal(10)),
    "m": (Kind.LENGTH, Decimal(1000)),
    "g": (Kind.MASS, Decimal(1)),
    "kg": (Kind.MASS, Decimal(1000)),
    "ml": (Kind.VOLUME, Decimal(1)),
    "l": (Kind.VOLUME, Decimal(1000)),
    "rpm": (Kind.SPEED, Decimal(1)),
    "dB": (Kind.SOUND, Decimal(1)),
    "pcs": (Kind.COUNT, Decimal(1)),
}


def plain(value: Decimal) -> Decimal:
    """The same number without trailing zeros or exponent: 60.0 and 6E+1 become 60."""
    return Decimal(format(value.normalize(), "f"))


def known_units() -> tuple[str, ...]:
    """Every unit FeedGap knows, longest first, so `mm` is tried before `m`."""
    return tuple(sorted(_UNITS, key=len, reverse=True))


def kind_of(unit: str) -> Kind | None:
    """The kind a unit measures, or None for an unknown unit."""
    entry = _UNITS.get(unit)
    return entry[0] if entry else None


def convert(value: Decimal, source: str, target: str) -> Decimal:
    """Convert `value` from unit `source` to unit `target`, exactly."""
    source_kind, source_factor = _lookup(source)
    target_kind, target_factor = _lookup(target)
    if source_kind is not target_kind:
        raise UnitError(f"Can't convert {source!r} ({source_kind}) to {target!r} ({target_kind}).")
    return value * source_factor / target_factor


def _lookup(unit: str) -> tuple[Kind, Decimal]:
    entry = _UNITS.get(unit)
    if entry is None:
        known = ", ".join(_UNITS)
        raise UnitError(f"Unknown unit {unit!r}. Known units: {known}.")
    return entry

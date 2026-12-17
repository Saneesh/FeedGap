"""Drawing realistic values for a pack's fields, and writing them as text."""

import random
from decimal import Decimal

from feedgap.packs.pack import FieldSpec
from feedgap.packs.units import Kind

# Values are drawn in these steps, so a width is 59.5 cm, never 59.4731 cm.
STEPS: dict[Kind, Decimal] = {
    Kind.LENGTH: Decimal("0.5"),
    Kind.MASS: Decimal("0.5"),
    Kind.VOLUME: Decimal(1),
    Kind.SPEED: Decimal(200),
    Kind.SOUND: Decimal(1),
    Kind.COUNT: Decimal(1),
}

# Clean values stay inside the middle of the plausible range, away from its edges.
_MARGIN = Decimal("0.1")


def plain(value: Decimal) -> Decimal:
    """The same number without trailing zeros or exponent: 60.0 becomes 60."""
    return Decimal(format(value.normalize(), "f"))


def candidates(spec: FieldSpec) -> tuple[Decimal, ...]:
    """Every value on the field's step grid inside the middle of its plausible range."""
    step = STEPS[spec.kind]
    span = spec.max - spec.min
    low, high = spec.min + span * _MARGIN, spec.max - span * _MARGIN
    count = int((spec.max - spec.min) / step) + 1
    grid = (spec.min + step * index for index in range(count))
    return tuple(plain(value) for value in grid if low <= value <= high)


def draw(spec: FieldSpec, rng: random.Random) -> Decimal:
    """A plausible value for the field."""
    return rng.choice(candidates(spec))


def number_text(value: Decimal) -> str:
    """A value as listing text: `60`, `85.5`."""
    return format(plain(value), "f")


def quantity_text(spec: FieldSpec, value: Decimal) -> str:
    """A value with its unit as listing text: `60 cm`, or `12` for a count."""
    if spec.kind is Kind.COUNT:
        return number_text(value)
    return f"{number_text(value)} {spec.unit}"

"""A condition on one attribute, such as "width at most 45 cm".

The same shape serves two purposes: a mission's requirements, and the filters the shopper passes
to `search_products`. Sharing it means a requirement is checked exactly the way a search applies it.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import convert, kind_of, known_units

# `Literal[...]` lists the only values allowed. Pydantic rejects anything else with a message that
# names them, which is what the model reads when it sends a wrong operator.
Operator = Literal["max", "min", "equals"]


class Filter(BaseModel):
    """`field` compared with `value` in `unit`: at most (`max`), at least (`min`) or `equals`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # The descriptions are part of the `search_products` schema the model reads.
    field: str = Field(description="A field name from list_fields, such as 'width'.")
    operator: Operator = Field(
        description="'max' (at most the value), 'min' (at least) or 'equals' (exactly)."
    )
    value: Decimal = Field(description="The number to compare with, such as 45.")
    unit: str = Field(
        description="The value's unit, such as 'cm'. Any unit of the same kind works."
    )


def filter_problem(condition: Filter, pack: CategoryPack) -> str | None:
    """Why `condition` can't apply to `pack`'s products, or None when it can."""
    names = tuple(spec.name for spec in pack.fields)
    if condition.field not in names:
        return (
            f"Category {pack.category!r} has no field {condition.field!r}. "
            f"Its fields: {', '.join(names)}."
        )
    spec = pack.field(condition.field)
    # Units for the same kind of quantity, e.g. mm, cm and m for a length.
    same_kind = ", ".join(unit for unit in known_units() if kind_of(unit) is spec.kind)
    unit_kind = kind_of(condition.unit)
    if unit_kind is None:
        return (
            f"Unknown unit {condition.unit!r} for field {condition.field!r}. "
            f"Use one of: {same_kind}."
        )
    if unit_kind is not spec.kind:
        return (
            f"Field {condition.field!r} is a {spec.kind}, but {condition.unit!r} measures "
            f"{unit_kind}. Use one of: {same_kind}."
        )
    return None


def meets(condition: Filter, value: Decimal | None, unit: str) -> bool:
    """True when `value`, in `unit`, passes `condition`. An empty value never passes.

    It is the same rule as the index's SQL filter (`<=`, `>=`, `=`, and NULL never matches), for
    checking a known value in Python, such as a product's true value in the answer key.
    """
    if value is None:
        return False
    target = convert(condition.value, condition.unit, unit)
    if condition.operator == "max":
        return value <= target
    if condition.operator == "min":
        return value >= target
    return value == target

"""The conflict check: one listing stating different values for the same field."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack, FieldSpec
from feedgap.packs.units import convert, plain
from feedgap.scan.gaps import scan_gaps
from feedgap.scan.text_values import find_values

# Values closer than this, relative to the smaller one, count as the same value.
CONFLICT_TOLERANCE = Decimal("0.01")


class ListingSource(StrEnum):
    """The parts of a listing a value can come from, in the order conflicts list them."""

    TITLE = "title"
    BULLETS = "bullets"
    DESCRIPTION = "description"
    ATTRIBUTE = "attribute"


@dataclass(frozen=True)
class Conflict:
    """A field the listing states differently in different places (or twice in one place)."""

    product_id: str
    field: str
    unit: str
    values: tuple[tuple[ListingSource, Decimal], ...]


def check_feed_conflicts(
    products: Iterable[Product], packs: Mapping[str, CategoryPack]
) -> tuple[Conflict, ...]:
    """The conflicts of every product, in product ID order."""
    ordered = sorted(products, key=lambda product: product.product_id)
    return tuple(
        conflict
        for product in ordered
        for conflict in check_conflicts(product, packs[product.category])
    )


def check_conflicts(product: Product, pack: CategoryPack) -> tuple[Conflict, ...]:
    """The product's conflicts, in pack field order."""
    stated = _stated(product, pack)
    conflicts: list[Conflict] = []
    for spec in pack.fields:
        found = tuple((source, value) for name, source, value in stated if name == spec.name)
        if _disagree(tuple(value for _, value in found)):
            conflicts.append(
                Conflict(
                    product_id=product.product_id, field=spec.name, unit=spec.unit, values=found
                )
            )
    return tuple(conflicts)


def _stated(product: Product, pack: CategoryPack) -> list[tuple[str, ListingSource, Decimal]]:
    """Every (field, source, value) the listing states, in source order, each once."""
    texts = (
        (ListingSource.TITLE, product.title),
        (ListingSource.BULLETS, "\n".join(product.bullets)),
        (ListingSource.DESCRIPTION, product.description),
    )
    stated = [
        (value.field, source, value.value)
        for source, text in texts
        for value in find_values(text, pack)
    ]
    unreliable = {gap.field for gap in scan_gaps(product, pack)}
    stated += [
        (spec.name, ListingSource.ATTRIBUTE, value)
        for spec in pack.fields
        if spec.name not in unreliable and (value := _attribute_value(product, spec)) is not None
    ]
    return stated


def _attribute_value(product: Product, spec: FieldSpec) -> Decimal | None:
    """The attribute in the pack's unit. Only called for fields the gap scan found usable."""
    attribute = product.attribute(spec.name)
    if attribute.value is None or attribute.unit is None:
        return None
    return plain(convert(attribute.value, attribute.unit, spec.unit))


def _disagree(values: tuple[Decimal, ...]) -> bool:
    if len(values) < 2:
        return False
    low, high = min(values), max(values)
    return (high - low) > low * CONFLICT_TOLERANCE

"""The gap scan: required fields that are empty, have an unusable unit or an implausible value."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import CategoryPack, FieldSpec
from feedgap.packs.units import convert, kind_of


class GapKind(StrEnum):
    """Why a required field can't be relied on."""

    MISSING = "missing"
    INVALID_UNIT = "invalid_unit"
    IMPLAUSIBLE = "implausible"


@dataclass(frozen=True)
class Gap:
    """One required field of one product that a shopper can't rely on."""

    product_id: str
    field: str
    kind: GapKind
    detail: str


def scan_feed_gaps(
    products: Iterable[Product], packs: Mapping[str, CategoryPack]
) -> tuple[Gap, ...]:
    """The gaps of every product, in product ID order."""
    ordered = sorted(products, key=lambda product: product.product_id)
    return tuple(gap for product in ordered for gap in scan_gaps(product, packs[product.category]))


def scan_gaps(product: Product, pack: CategoryPack) -> tuple[Gap, ...]:
    """The product's gaps in pack field order: at most one per field."""
    gaps: list[Gap] = []
    for spec in pack.fields:
        found = _gap(spec, product.attribute(spec.name))
        if found:
            kind, detail = found
            gaps.append(
                Gap(product_id=product.product_id, field=spec.name, kind=kind, detail=detail)
            )
    return tuple(gaps)


def _gap(spec: FieldSpec, attribute: Attribute) -> tuple[GapKind, str] | None:
    """The first rule the attribute breaks: missing, then unit, then range."""
    if attribute.value is None:
        return GapKind.MISSING, f"No value for {spec.name}."
    unit = attribute.unit or ""
    unit_kind = kind_of(unit)
    if not unit:
        return GapKind.INVALID_UNIT, f"{spec.name} has no unit; expected a {spec.kind}."
    if unit_kind is None:
        return GapKind.INVALID_UNIT, f"{spec.name} has unknown unit {unit!r}."
    if unit_kind is not spec.kind:
        return (
            GapKind.INVALID_UNIT,
            f"{spec.name} has unit {unit!r}, a {unit_kind}, not a {spec.kind}.",
        )
    value = convert(attribute.value, unit, spec.unit)
    if not spec.min <= value <= spec.max:
        return GapKind.IMPLAUSIBLE, (
            f"{spec.name} is {_text(attribute.value)} {unit}, outside the plausible range "
            f"{_text(spec.min)}-{_text(spec.max)} {spec.unit}."
        )
    return None


def _text(value: Decimal) -> str:
    return format(value.normalize(), "f")

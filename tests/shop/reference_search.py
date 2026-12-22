"""The stage 2 search, kept as it was, so the SQL search can be checked against it.

This is a copy of the Python-loop `search_products` from stage 2, before the search moved to the
SQLite index. The equivalence test runs both on the same feed and filters and expects equal results.
"""

from collections.abc import Mapping, Sequence

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import convert
from feedgap.scan.gaps import scan_gaps
from feedgap.shop.filters import Filter
from feedgap.shop.tools import ToolResult, quantity
from feedgap.shop.view import FeedView


def reference_search(
    view: FeedView, category: str, filters: Sequence[Filter | Mapping[str, object]], limit: int
) -> ToolResult:
    """What stage 2's `search_products` returned for valid arguments."""
    pack = view.packs[category]
    checked = tuple(Filter.model_validate(raw) for raw in filters)
    products = sorted(
        (product for product in view.products.values() if product.category == category),
        key=lambda product: product.product_id,
    )
    matches = [product for product in products if _meets_all(product, checked, pack)]
    return {
        "category": category,
        "matched": len(matches),
        "products": [_summary(product, checked) for product in matches[:limit]],
    }


def _meets_all(product: Product, filters: tuple[Filter, ...], pack: CategoryPack) -> bool:
    flagged = {gap.field for gap in scan_gaps(product, pack)}
    return all(_meets(product, condition, pack, flagged) for condition in filters)


def _meets(product: Product, condition: Filter, pack: CategoryPack, flagged: set[str]) -> bool:
    attribute = product.attribute(condition.field)
    if condition.field in flagged or attribute.value is None or attribute.unit is None:
        return False
    unit = pack.field(condition.field).unit
    value = convert(attribute.value, attribute.unit, unit)
    target = convert(condition.value, condition.unit, unit)
    if condition.operator == "max":
        return value <= target
    if condition.operator == "min":
        return value >= target
    return value == target


def _summary(product: Product, filters: tuple[Filter, ...]) -> ToolResult:
    summary: ToolResult = {"product_id": product.product_id, "title": product.title}
    for condition in filters:
        summary[condition.field] = quantity(product.attribute(condition.field))
    return summary

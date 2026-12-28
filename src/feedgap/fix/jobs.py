"""Fix jobs: one (product, field) for the Fixer to look for, made from the gap scan.

Every gap kind makes a job: a missing value, a unit that can't be used, or an implausible value.
Conflicts never do, because the listing already states both values and only the merchant knows
which is right (design.md, decision 1).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.scan.gaps import GapKind, scan_feed_gaps


@dataclass(frozen=True)
class FixJob:
    """One field of one product whose value the Fixer should look for in the listing's text."""

    merchant_id: str
    product_id: str
    field: str
    gap_kind: GapKind


def fix_jobs(products: Iterable[Product], packs: Mapping[str, CategoryPack]) -> tuple[FixJob, ...]:
    """One job per gap, in product ID order, then pack field order (the scan's own order)."""
    listed = tuple(products)
    merchants = {product.product_id: product.merchant_id for product in listed}
    return tuple(
        FixJob(
            merchant_id=merchants[gap.product_id],
            product_id=gap.product_id,
            field=gap.field,
            gap_kind=gap.kind,
        )
        for gap in scan_feed_gaps(listed, packs)
    )

"""Fix jobs: one (product, field) for the Fixer to look for, made from the gap scan.

Every gap kind makes a job: a missing value, a unit that can't be used, or an implausible value.
Conflicts never do, because the listing already states both values and only the merchant knows
which is right (design.md, decision 1).

Image jobs (stage 8) come from the text pass's results instead: each job the text pass ended
`not_found`. Text is the cheaper reader, so it goes first; a job it settled, or must rerun after an
error, gets no image job (stage 8 design.md, decision 5).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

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


class TextResult(Protocol):
    """What `image_jobs` reads from a proposals line. A Protocol matches by shape, so this module
    needn't import `proposals.py`, which imports the loop, which imports this module."""

    @property
    def pass_(self) -> str: ...
    @property
    def outcome(self) -> str: ...
    @property
    def merchant_id(self) -> str: ...
    @property
    def product_id(self) -> str: ...
    @property
    def field(self) -> str: ...
    @property
    def gap_kind(self) -> str: ...


def image_jobs(text_results: Iterable[TextResult]) -> tuple[FixJob, ...]:
    """One image job per text-pass line that ended `not_found`, in the file's order."""
    return tuple(
        FixJob(
            merchant_id=line.merchant_id,
            product_id=line.product_id,
            field=line.field,
            gap_kind=GapKind(line.gap_kind),
        )
        for line in text_results
        if line.pass_ == "text" and line.outcome == "not_found"
    )

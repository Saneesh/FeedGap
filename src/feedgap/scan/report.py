"""Plain-text reports of scan findings and of their comparison with an answer key."""

from collections import Counter

from feedgap.packs.units import plain
from feedgap.scan.compare import CONFLICT, KINDS, Comparison, Finding
from feedgap.scan.conflicts import Conflict
from feedgap.scan.gaps import Gap


def findings_report(gaps: tuple[Gap, ...], conflicts: tuple[Conflict, ...]) -> list[str]:
    """Each product with findings, its findings below it, then a count of each kind."""
    rows = sorted(
        [(gap.product_id, gap.kind.value, gap.field, gap.detail) for gap in gaps]
        + [(c.product_id, CONFLICT, c.field, _conflict_detail(c)) for c in conflicts]
    )
    lines: list[str] = []
    current = ""
    for product_id, kind, field, detail in rows:
        if product_id != current:
            lines.append(product_id)
            current = product_id
        lines.append(f"  {kind:<13}{field:<16}{detail}")
    counts = Counter(kind for _, kind, _, _ in rows)
    products = len({product_id for product_id, _, _, _ in rows})
    lines += ["", f"Findings ({products} products)"]
    lines += [f"  {kind:<14}{counts[kind]}" for kind in KINDS]
    return lines


def comparison_report(comparison: Comparison) -> list[str]:
    """A found / missed / extra table per kind, then every missed and extra finding."""
    lines = ["", f"{'kind':<14}{'found':>5}{'missed':>8}{'extra':>7}"]
    lines += [
        f"{row.kind:<14}{len(row.found):>5}{len(row.missed):>8}{len(row.extra):>7}"
        for row in comparison.rows
    ]
    details = [
        _detail(label, finding)
        for row in comparison.rows
        for label, findings in (("missed", row.missed), ("extra", row.extra))
        for finding in findings
    ]
    if comparison.matches:
        lines += ["", "Matches the answer key: nothing missed, nothing found in addition."]
    else:
        lines += ["", "Differences from the answer key:", *details]
    return lines


def _detail(label: str, finding: Finding) -> str:
    return f"  {label:<8}{finding.product_id} {finding.field} ({finding.kind})"


def _conflict_detail(conflict: Conflict) -> str:
    stated = (f"{source.value} {plain(value)} {conflict.unit}" for source, value in conflict.values)
    return ", ".join(stated)

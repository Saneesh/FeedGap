"""Comparing scan findings with an answer key: found, missed and found in addition, per kind."""

from collections.abc import Iterable
from dataclasses import dataclass

from feedgap.scan.conflicts import Conflict
from feedgap.scan.gaps import Gap, GapKind
from feedgap.synth.answer_key import AnswerKey
from feedgap.synth.plant import ProblemKind

CONFLICT = "conflict"
KINDS: tuple[str, ...] = (*(kind.value for kind in GapKind), CONFLICT)

# The finding each planted problem kind should cause.
EXPECTED_KIND: dict[ProblemKind, str] = {
    ProblemKind.MISSING_TEXT: GapKind.MISSING.value,
    ProblemKind.MISSING_IMAGE: GapKind.MISSING.value,
    ProblemKind.MISSING_NOWHERE: GapKind.MISSING.value,
    ProblemKind.WRONG_UNIT: GapKind.IMPLAUSIBLE.value,
    ProblemKind.CONFLICT: CONFLICT,
}


@dataclass(frozen=True, order=True)
class Finding:
    """One finding, reduced to what the comparison matches on."""

    product_id: str
    field: str
    kind: str


@dataclass(frozen=True)
class KindResult:
    """The comparison for one kind of finding."""

    kind: str
    found: tuple[Finding, ...]
    missed: tuple[Finding, ...]
    extra: tuple[Finding, ...]


@dataclass(frozen=True)
class Comparison:
    """The comparison for every kind, in a fixed order."""

    rows: tuple[KindResult, ...]

    @property
    def matches(self) -> bool:
        """True when nothing was missed and nothing was found in addition."""
        return all(not row.missed and not row.extra for row in self.rows)


def findings_of(gaps: Iterable[Gap], conflicts: Iterable[Conflict]) -> set[Finding]:
    """The scan's gaps and conflicts as findings."""
    return {Finding(gap.product_id, gap.field, gap.kind.value) for gap in gaps} | {
        Finding(conflict.product_id, conflict.field, CONFLICT) for conflict in conflicts
    }


def expected_findings(key: AnswerKey) -> set[Finding]:
    """The findings the answer key's planted problems should cause."""
    return {
        Finding(entry.product_id, entry.field, EXPECTED_KIND[entry.kind]) for entry in key.entries
    }


def compare(expected: set[Finding], found: set[Finding]) -> Comparison:
    """Found, missed and found in addition, for each kind of finding."""
    return Comparison(
        rows=tuple(
            KindResult(
                kind=kind,
                found=_of_kind(expected & found, kind),
                missed=_of_kind(expected - found, kind),
                extra=_of_kind(found - expected, kind),
            )
            for kind in KINDS
        )
    )


def _of_kind(findings: set[Finding], kind: str) -> tuple[Finding, ...]:
    return tuple(sorted(finding for finding in findings if finding.kind == kind))

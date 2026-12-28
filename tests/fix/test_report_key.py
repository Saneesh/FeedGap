from decimal import Decimal

from feedgap.fix.proposals import ProposalLine
from feedgap.fix.report import KeyComparison, compare_with_key, key_lines
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind


def line(
    product_id: str, field: str, outcome: str, value: str | None = None, unit: str | None = None
) -> ProposalLine:
    return ProposalLine(
        merchant_id="demo",
        product_id=product_id,
        field=field,
        gap_kind="missing",
        outcome=outcome,
        run_id="run",
        trace_id=None,
        value=Decimal(value) if value else None,
        unit=unit,
        source="description" if value else None,
        quote="q" if value else None,
        error="boom" if outcome == "error" else None,
        rounds=(),
    )


def entry(product_id: str, field: str, kind: ProblemKind, sources: tuple[str, ...]) -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field=field,
        kind=kind,
        true_value="56.5",
        unit="cm",
        feed_value=None,
        sources=sources,
        stated_values={},
    )


KEY = AnswerKey(
    format_version=1,
    seed=7,
    product_count=6,
    problems=(
        entry("DW-001", "width", ProblemKind.MISSING_TEXT, ("description", "image")),
        entry("DW-002", "width", ProblemKind.MISSING_TEXT, ("description", "image")),
        entry("DW-003", "width", ProblemKind.MISSING_IMAGE, ("image",)),
        entry("DW-004", "width", ProblemKind.MISSING_TEXT, ("description", "image")),
        entry("DW-005", "width", ProblemKind.MISSING_NOWHERE, ()),
        entry("DW-006", "depth", ProblemKind.MISSING_IMAGE, ("image",)),
        entry("DW-009", "width", ProblemKind.CONFLICT, ("title",)),
    ),
)


def test_each_job_is_counted_against_the_key() -> None:
    lines = (
        line("DW-001", "width", "proposed", "565", "mm"),  # right, in mm for a cm field
        line("DW-002", "width", "proposed", "60", "cm"),  # wrong value
        line("DW-003", "width", "proposed", "56.5", "cm"),  # only in the image: wrong
        line("DW-004", "width", "not_found"),  # the text states it: missed
        line("DW-005", "width", "rejected"),  # stated nowhere: right not found
        line("DW-006", "depth", "not_found"),  # only in the image: right not found
        line("DW-007", "width", "proposed", "60", "cm"),  # no problem in the key: unkeyed
        line("DW-008", "width", "error"),  # not judged
    )

    result = compare_with_key(lines, KEY)

    assert result == KeyComparison(
        right=1,
        wrong=2,
        missed=1,
        right_not_found=2,
        unkeyed=1,
        not_judged=1,
        wrong_lines=(
            "DW-002 width: proposed 60 cm, true 56.5 cm",
            "DW-003 width: proposed 56.5 cm, but the text doesn't state it (it is in: image)",
        ),
    )


def test_the_summary_lines() -> None:
    result = compare_with_key((line("DW-003", "width", "proposed", "56.5", "cm"),), KEY)

    assert key_lines(result) == [
        "Answer key: right 0, wrong 1, missed 0, right not found 0, unkeyed 0, not judged 0",
        "Wrong:",
        "  DW-003 width: proposed 56.5 cm, but the text doesn't state it (it is in: image)",
    ]

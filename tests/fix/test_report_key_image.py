"""The answer-key comparison for the image pass (stage 8).

In the image pass the spec image is a source too, so a value the key says the image states counts
as stated: proposing it is right, and missing it is a miss. A `missing_nowhere` value is stated
nowhere, so proposing one is wrong in either pass. The text pass's counts don't change.
"""

from decimal import Decimal

from feedgap.fix.proposals import Pass, ProposalLine
from feedgap.fix.report import compare_with_key
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind


def _line(
    product_id: str, outcome: str, value: str | None = None, pass_: Pass = "image"
) -> ProposalLine:
    return ProposalLine(
        pass_=pass_,
        merchant_id="demo",
        product_id=product_id,
        field="width",
        gap_kind="missing",
        outcome=outcome,
        run_id="run",
        trace_id=None,
        value=Decimal(value) if value else None,
        unit="cm" if value else None,
        source="image" if value else None,
        quote="Width 56.5 cm" if value else None,
        error=None,
        rounds=(),
    )


def _entry(product_id: str, kind: ProblemKind, sources: tuple[str, ...]) -> KeyEntry:
    return KeyEntry(
        product_id=product_id,
        field="width",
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
    product_count=4,
    problems=(
        _entry("DW-001", ProblemKind.MISSING_IMAGE, ("image",)),
        _entry("DW-002", ProblemKind.MISSING_IMAGE, ("image",)),
        _entry("DW-003", ProblemKind.MISSING_NOWHERE, ()),
        _entry("DW-004", ProblemKind.MISSING_NOWHERE, ()),
    ),
)


def test_in_the_image_pass_a_value_the_image_states_counts_as_stated() -> None:
    lines = (
        _line("DW-001", "proposed", "56.5"),  # right: the image states it
        _line("DW-002", "not_found"),  # missed: the image states it
        _line("DW-004", "not_found"),  # right not found: stated nowhere
    )

    result = compare_with_key(lines, KEY)

    assert (result.right, result.wrong, result.missed, result.right_not_found) == (1, 0, 1, 1)


def test_a_missing_nowhere_job_that_ends_proposed_is_wrong_and_listed() -> None:
    result = compare_with_key((_line("DW-003", "proposed", "56.5"),), KEY)

    assert (result.right, result.wrong) == (0, 1)
    assert result.wrong_lines == (
        "DW-003 width: proposed 56.5 cm, but the image pass's sources don't state it "
        "(it is in: nowhere)",
    )


def test_the_text_passs_counts_are_unchanged() -> None:
    lines = (
        _line("DW-001", "proposed", "56.5", pass_="text"),  # wrong: the text doesn't state it
        _line("DW-002", "not_found", pass_="text"),  # right not found, on text alone
    )

    result = compare_with_key(lines, KEY)

    assert (result.right, result.wrong, result.missed, result.right_not_found) == (0, 1, 0, 1)
    assert result.wrong_lines == (
        "DW-001 width: proposed 56.5 cm, but the text doesn't state it (it is in: image)",
    )

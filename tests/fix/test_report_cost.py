from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from feedgap import cli
from feedgap.fix.proposals import CallLine, CheckLine, ProposalLine, RoundLine
from feedgap.fix.report import cost_report

runner = CliRunner()


def call(role: str, round_number: int, cost: str, reasoning: int | None = 5) -> CallLine:
    return CallLine(
        role=role,
        round=round_number,
        prompt_id=f"{role}/v1",
        model="groq:openai/gpt-oss-20b",
        started_at=datetime(2026, 12, 28, tzinfo=UTC),
        duration_seconds=0.5,
        input_tokens=100,
        output_tokens=20,
        reasoning_tokens=reasoning,
        cost=Decimal(cost),
        attempts=1,
        cached=False,
        answer={},
    )


def job(product_id: str, gap_kind: str, outcome: str) -> ProposalLine:
    check = CheckLine(passed=False, reasons=("x",))
    return ProposalLine(
        merchant_id="demo",
        product_id=product_id,
        field="width",
        gap_kind=gap_kind,
        outcome=outcome,
        run_id=product_id,
        trace_id=None,
        value=None,
        unit=None,
        source=None,
        quote=None,
        error=None,
        rounds=(
            RoundLine(number=1, check=check, verdict=None, calls=(call("fixer", 1, "0.0001"),)),
            RoundLine(
                number=2,
                check=CheckLine(passed=True, reasons=()),
                verdict=None,
                calls=(call("fixer", 2, "0.0002"), call("critic", 2, "0.0003")),
            ),
        ),
    )


LINES = (
    job("DW-001", "missing", "rejected"),
    job("DW-002", "missing", "rejected"),
    job("DW-003", "implausible", "rejected"),
)


def test_the_report_counts_outcomes_and_groups_calls_by_role_prompt_and_gap_kind() -> None:
    assert cost_report(LINES) == [
        "Jobs:     3",
        "Outcomes: proposed 0, not_found 0, rejected 3, error 0",
        "",
        "By role       calls  input  output  reasoning  cost",
        "  critic          3    300      60         15  $0.0009",
        "  fixer           6    600     120         30  $0.0009",
        "By prompt",
        "  critic/v1       3    300      60         15  $0.0009",
        "  fixer/v1        6    600     120         30  $0.0009",
        "By gap kind",
        "  implausible     3    300      60         15  $0.0006",
        "  missing         6    600     120         30  $0.0012",
        "Total             9    900     180         45  $0.0018",
    ]


def test_an_unreported_count_shows_as_a_dash() -> None:
    line = job("DW-001", "missing", "rejected")
    first = line.rounds[0].model_copy(update={"calls": (call("fixer", 1, "0.0001", None),)})
    unreported = line.model_copy(update={"rounds": (first, *line.rounds[1:])})

    report = cost_report((unreported,))

    assert "  fixer           2    200      40          -  $0.0003" in report


@pytest.mark.usefixtures("isolated")
def test_fix_report_prints_it_from_the_file_with_no_feed_and_no_model(tmp_path: Path) -> None:
    path = tmp_path / "proposals.jsonl"
    path.write_text("".join(line.model_dump_json() + "\n" for line in LINES), encoding="utf-8")

    result = runner.invoke(cli.app, ["fix", "--report", str(path)])

    assert result.exit_code == 0, result.output
    assert "Total             9    900     180         45  $0.0018" in result.output


@pytest.mark.usefixtures("isolated")
def test_fix_without_a_feed_or_a_report_is_refused() -> None:
    result = runner.invoke(cli.app, ["fix"])

    assert result.exit_code == 1
    assert "Give a feed" in result.output


# The image pass's report (stage 8): the vision role and the three image-job prompts are rows,
# and the outcomes are given per pass. A text-only file's report is as it was (the test above).


def image_job(product_id: str, outcome: str) -> ProposalLine:
    def made(role: str, prompt_id: str, model: str, cost: str) -> CallLine:
        return call(role, 1, cost).model_copy(update={"prompt_id": prompt_id, "model": model})

    calls = (
        made("vision", "transcriber/v1", "groq:qwen/qwen3.8-27b", "0.002"),
        made("fixer", "fixer/v2", "groq:openai/gpt-oss-20b", "0.0001"),
        made("critic", "image_critic/v1", "groq:qwen/qwen3.8-27b", "0.002"),
    )
    if outcome != "proposed":
        calls = calls[:2]
    round_one = RoundLine(number=1, check=None, verdict=None, calls=calls)
    return job(product_id, "missing", outcome).model_copy(
        update={"pass_": "image", "rounds": (round_one,)}
    )


def test_an_image_files_report_has_the_vision_role_its_prompts_and_outcomes_by_pass() -> None:
    report = cost_report((image_job("DW-010", "proposed"), image_job("DW-011", "not_found")))

    assert report[:4] == [
        "Jobs:     2",
        "Outcomes: proposed 1, not_found 1, rejected 0, error 0",
        "  image   proposed 1, not_found 1, rejected 0, error 0",
        "",
    ]
    assert "  vision          2    200      40         10  $0.004" in report
    for prompt_id in ("transcriber/v1", "fixer/v2", "image_critic/v1"):
        assert any(row.startswith(f"  {prompt_id}") for row in report), prompt_id


def test_a_report_over_both_passes_gives_each_pass_its_outcomes() -> None:
    report = cost_report((*LINES, image_job("DW-010", "proposed")))

    assert report[1:4] == [
        "Outcomes: proposed 1, not_found 0, rejected 3, error 0",
        "  text    proposed 0, not_found 0, rejected 3, error 0",
        "  image   proposed 1, not_found 0, rejected 0, error 0",
    ]

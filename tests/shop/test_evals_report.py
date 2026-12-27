"""Tests for `feedgap evals report` (task 6.1), on a prepared sweep batch: one line per setup, the
baseline, each persona's scores and the recommendation. The runs and their verdicts are prepared
by hand, and any model call fails the test."""

import json
from collections.abc import Iterable, Mapping
from decimal import Decimal
from pathlib import Path

import pytest
from test_shop_cli import MISSION, refuse_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.evals import command as evals_command
from feedgap.losses.classify import Judgement, Verdict
from feedgap.losses.report import JudgedRun, Selection
from feedgap.retrieval.truth import Truth
from feedgap.runs.store import BatchRecord, BatchStatus, RunStore
from feedgap.shop.agent import Outcome, RunRecord, Step, utc_now
from feedgap.shop.missions import Mission
from feedgap.swarm.plan import Plan
from feedgap.synth.answer_key import FORMAT_VERSION

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

STORE = Path("data") / "runs" / "runs.sqlite"
BATCH_ID = "sweep-1"
PERSONAS = ("careful/v1", "hurried/v1")

# Each run of the batch: (runner, effort, max steps, persona, cost, verdict). Two cells a setup.
# workflow/default/3 failed its first run, which is more than a 0.9 bar allows of 2 cells, so its
# second cell was skipped.
RUNS = [
    ("agent", None, 8, "careful/v1", "0.004", Verdict.RIGHT_PICK),
    ("agent", None, 8, "hurried/v1", "0.004", Verdict.RIGHT_PICK),
    ("agent", "low", 8, "careful/v1", "0.002", Verdict.RIGHT_PICK),
    ("agent", "low", 8, "hurried/v1", "0.002", Verdict.RIGHT_PICK),
    ("workflow", None, 3, "careful/v1", "0.001", Verdict.MISSED),
    ("workflow", "low", 3, "careful/v1", "0.001", Verdict.RIGHT_PICK),
    ("workflow", "low", 3, "hurried/v1", "0.001", Verdict.RIGHT_PICK),
]


def a_record(number: int, run: tuple[str, str | None, int, str, str, Verdict]) -> RunRecord:
    runner_name, effort, steps, persona, cost, _ = run
    step = Step(
        reply_id=None,
        started_at=utc_now(),
        duration_seconds=1.5,
        finish_reason="stop",
        text="",
        tool_calls=(),
        input_tokens=1000,
        output_tokens=100,
        reasoning_tokens=None,
        cache_read_tokens=None,
        cost=Decimal(cost),
        attempts=1,
        rate_limit_wait_seconds=0.0,
        cached=False,
    )
    return RunRecord(
        run_id=f"run-{number}",
        trace_id=None,
        mission_id=MISSION,
        provider="groq",
        model="openai/gpt-oss-20b",
        prompt_id="shopper/v2",
        prompt_fingerprint="0" * 64,
        tools_fingerprint="1" * 64,
        code_version="0.1.0",
        price_version="2026-12-22",
        started_at=utc_now(),
        outcome=Outcome.PICKED,
        pick=None,
        error=None,
        steps=(step,),
        runner=runner_name,
        persona_id=persona,
        persona_fingerprint=None,
        batch_id=BATCH_ID,
        repeat=1,
        merchant_id="demo",
        feed_fingerprint="f" * 64,
        reasoning_effort=effort,
        max_steps=steps,
    )


def judge_as_prepared(verdicts: Mapping[str, Verdict]) -> object:
    """A stand-in for stage 5's judge that gives each run its prepared verdict."""

    def judge(
        records: Iterable[RunRecord], missions: Mapping[str, Mission], truth: Truth, fp: str
    ) -> Selection:
        judged = tuple(JudgedRun(r, Judgement(verdicts[r.run_id])) for r in records)
        return Selection(judged, other_feed=0, unknown_mission=0)

    return judge


def write_bar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minimum: float = 0.9) -> None:
    bar = tmp_path / "quality_bar.json"
    bar.write_text(json.dumps({"id": "bar/v1", "min_pass_rate": minimum, "reason": "a test bar"}))
    monkeypatch.setattr(evals_command, "bar_path", lambda: bar)


@pytest.fixture
def batch(monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path) -> list[str]:
    return prepared_batch(monkeypatch, feed, tmp_path)


def prepared_batch(monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path) -> list[str]:
    """A stored sweep batch of 4 setups with its runs, a 0.9 bar and an answer key; returns the
    options naming the batch, feed and answer key. `feedgap evals choose`'s tests use it too."""
    refuse_model(monkeypatch)
    plan = Plan(
        personas=PERSONAS,
        missions=(MISSION,),
        repeats=1,
        runners=("agent", "workflow"),
        prompt_id="shopper/v2",
        model="groq:openai/gpt-oss-20b",
        feed_fingerprint="f" * 64,
        efforts=(None, "low"),
        max_steps=(8,),
        eliminates=True,
    )
    store = RunStore.open(STORE)
    store.save_batch(
        BatchRecord(
            batch_id=BATCH_ID,
            started_at=utc_now(),
            plan=plan.to_mapping(),
            run_budget=Decimal("0.02"),
            batch_budget=Decimal("0.50"),
            status=BatchStatus.DONE,
            cost=Decimal("0.015"),
        )
    )
    records = [a_record(number, run) for number, run in enumerate(RUNS)]
    for record in records:
        store.save(record)
    verdicts = {record.run_id: run[-1] for record, run in zip(records, RUNS, strict=True)}
    monkeypatch.setattr(evals_command, "judge_runs", judge_as_prepared(verdicts))
    write_bar(tmp_path, monkeypatch)
    answer_key = tmp_path / "answer_key.json"
    answer_key.write_text(
        json.dumps(
            {"format_version": FORMAT_VERSION, "seed": 1, "product_count": 0, "problems": []}
        )
    )
    return ["--batch", BATCH_ID, "--feed", str(feed), "--answer-key", str(answer_key)]


def line_of(output: str, setup_id: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(setup_id + " "))


def test_the_report_scores_each_setup_and_recommends_the_cheapest_that_clears(
    batch: list[str],
) -> None:
    result = runner.invoke(cli.app, ["evals", "report", *batch])

    assert result.exit_code == 0, result.output
    out = result.stdout
    assert "Batch sweep-1: 4 setups on groq:openai/gpt-oss-20b" in out
    assert "Bar: bar/v1: pass rate at least 0.9" in out
    baseline = line_of(out, "agent/default/8")
    for part in ("2/2", "1.00", "$0.004", "cleared, baseline"):
        assert part in baseline
    assert "eliminated" in line_of(out, "workflow/default/3")
    assert "1/2" in line_of(out, "workflow/default/3")
    assert "  agent/low/8: pass rate +0.00, cost per completed mission -50%" in out
    assert "  workflow/low/3: careful/v1 1.00 (1/1), hurried/v1 1.00 (1/1)" in out
    assert (
        "Recommended: workflow/low/3, the cheapest setup that clears bar/v1, "
        "at $0.001 per completed mission."
    ) in out


def test_with_no_bar_the_report_says_so_and_recommends_nothing(
    batch: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(evals_command, "bar_path", lambda: tmp_path / "no_bar.json")

    result = runner.invoke(cli.app, ["evals", "report", *batch])

    assert result.exit_code == 0, result.output
    assert "Bar: no bar set" in result.stdout
    assert "No bar is set, so nothing is recommended." in result.stdout


def test_an_unknown_batch_is_refused(batch: list[str]) -> None:
    options = ["--batch", "no-such-batch", *batch[2:]]

    result = runner.invoke(cli.app, ["evals", "report", *options])

    assert result.exit_code == 1
    assert "no-such-batch" in result.output

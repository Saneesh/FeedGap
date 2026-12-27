"""The chosen setup file (task 6.2): what `feedgap evals choose` records, and the setups it
refuses. The results are prepared by hand; no model is called."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from feedgap.evals.bar import QualityBar
from feedgap.evals.chosen import (
    ChoiceError,
    ChosenEvalSet,
    choose,
    load_chosen,
    write_chosen,
)
from feedgap.evals.report import SetupResult, setup_results
from feedgap.evals.scores import RunScore
from feedgap.evals.setups import Setup
from feedgap.losses.classify import Verdict

BAR = QualityBar(id="bar/v1", min_pass_rate=0.9, reason="a test bar")
MODEL = "groq:openai/gpt-oss-20b"
BASELINE = Setup.of("agent", None, 8)
AGENT_LOW = Setup.of("agent", "low", 4)
WORKFLOW_LOW = Setup.of("workflow", "low", 3)
EVAL_SET = ChosenEvalSet(personas=("careful/v1", None), missions=("m1",), repeats=1)
# The batch's eval set and feed, which every `choose` call passes.
BATCH = {"eval_set": EVAL_SET, "feed_fingerprint": "f" * 64}


def results(bar: QualityBar | None = BAR) -> tuple[SetupResult, ...]:
    """The baseline passes 18 of 18, agent/low/4 is eliminated after 2 failures, workflow/low/3
    passes 17 of 18 at $0.001 a run."""
    scored = (
        [(BASELINE, RunScore(Verdict.RIGHT_PICK, Decimal("0.004"), 8, 2.0, "careful/v1"))] * 18
        + [(AGENT_LOW, RunScore(Verdict.MISSED, Decimal("0.002"), 4, 2.0, "careful/v1"))] * 2
        + [(WORKFLOW_LOW, RunScore(Verdict.RIGHT_PICK, Decimal("0.001"), 3, 1.0, "careful/v1"))]
        * 17
        + [(WORKFLOW_LOW, RunScore(Verdict.MISSED, Decimal("0.001"), 3, 1.0, "careful/v1"))]
    )
    planned = {BASELINE: 18, AGENT_LOW: 18, WORKFLOW_LOW: 18}
    return setup_results(planned, scored, bar, eliminates=True)


def test_a_cleared_setup_is_chosen_with_its_scores_bar_batch_and_tolerance() -> None:
    chosen = choose(
        results(),
        "workflow/low/3",
        BAR,
        batch_id="sweep-1",
        prompt_id="shopper/v2",
        model=MODEL,
        **BATCH,
    )

    assert chosen.setup.runner == "workflow"
    assert chosen.setup.effort == "low"
    assert chosen.setup.max_steps == 3
    # The workflow runs its own prompt, not the agent's.
    assert chosen.setup.prompt_id == "workflow/v1"
    assert chosen.setup.model == MODEL
    assert chosen.setup.id == "workflow/low/3"
    assert chosen.bar_id == "bar/v1"
    assert chosen.batch_id == "sweep-1"
    assert chosen.cost_tolerance == 0.1
    assert chosen.eval_set == EVAL_SET
    assert chosen.feed_fingerprint == "f" * 64
    assert (chosen.scores.runs, chosen.scores.passed) == (18, 17)
    assert chosen.scores.pass_rate == pytest.approx(17 / 18)
    assert round(chosen.scores.cost_per_completed, 5) == Decimal("0.00106")


def test_the_agent_keeps_the_batch_prompt() -> None:
    chosen = choose(
        results(),
        "agent/default/8",
        BAR,
        batch_id="sweep-1",
        prompt_id="shopper/v2",
        model=MODEL,
        **BATCH,
    )

    assert chosen.setup.prompt_id == "shopper/v2"
    assert chosen.setup.effort is None


def test_an_eliminated_setup_is_refused() -> None:
    with pytest.raises(ChoiceError, match=r"agent/low/4 didn't clear the bar: eliminated"):
        choose(
            results(), "agent/low/4", BAR, batch_id="sweep-1", prompt_id="p", model=MODEL, **BATCH
        )


def test_a_setup_not_in_the_batch_is_refused_naming_the_batch_setups() -> None:
    with pytest.raises(ChoiceError) as error:
        choose(
            results(), "agent/high/8", BAR, batch_id="sweep-1", prompt_id="p", model=MODEL, **BATCH
        )

    assert "agent/high/8 is not in batch sweep-1" in str(error.value)
    assert "workflow/low/3" in str(error.value)


def test_with_no_bar_nothing_can_be_chosen() -> None:
    with pytest.raises(ChoiceError, match="no bar is set"):
        choose(
            results(None), "workflow/low/3", None, batch_id="b", prompt_id="p", model=MODEL, **BATCH
        )


def test_a_tolerance_below_0_is_refused() -> None:
    with pytest.raises(ChoiceError, match="tolerance"):
        choose(
            results(),
            "workflow/low/3",
            BAR,
            batch_id="b",
            prompt_id="p",
            model=MODEL,
            cost_tolerance=-0.1,
            **BATCH,
        )


def test_the_file_round_trips_and_keeps_the_cost_exact(tmp_path: Path) -> None:
    chosen = choose(
        results(),
        "workflow/low/3",
        BAR,
        batch_id="sweep-1",
        prompt_id="shopper/v2",
        model=MODEL,
        **BATCH,
    )
    path = tmp_path / "data" / "chosen_setup.json"

    write_chosen(path, chosen)

    assert load_chosen(path) == chosen
    raw = json.loads(path.read_text(encoding="utf-8"))
    # A cost is written as text, so no digit is lost to a float.
    assert isinstance(raw["scores"]["cost_per_completed"], str)


def test_no_file_means_no_setup_chosen(tmp_path: Path) -> None:
    assert load_chosen(tmp_path / "chosen_setup.json") is None

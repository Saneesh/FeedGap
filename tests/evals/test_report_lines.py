"""The evals report (task 6.1): one line per setup, the baseline, scores per persona and the
recommendation. The runs' scores are prepared by hand; no model is called."""

from decimal import Decimal

from feedgap.evals.bar import QualityBar
from feedgap.evals.report import (
    SetupStatus,
    recommend,
    report_lines,
    setup_results,
)
from feedgap.evals.scores import RunScore
from feedgap.evals.setups import Setup
from feedgap.losses.classify import Verdict

BAR = QualityBar(id="bar/v1", min_pass_rate=0.9, reason="a test bar")
BASELINE = Setup.of("agent", None, 8)
AGENT_LOW = Setup.of("agent", "low", 4)
WORKFLOW_LOW = Setup.of("workflow", "low", 3)


def runs(
    setup: Setup,
    passing: int,
    failing: int = 0,
    *,
    cost: str = "0.001",
    persona: str = "careful/v1",
    failed_as: Verdict = Verdict.MISSED,
) -> list[tuple[Setup, RunScore]]:
    """`passing` right picks and `failing` other verdicts for `setup`, each costing `cost`."""
    verdicts = [Verdict.RIGHT_PICK] * passing + [failed_as] * failing
    return [(setup, RunScore(v, Decimal(cost), setup.max_steps, 2.0, persona)) for v in verdicts]


def test_the_cheapest_setup_per_completed_mission_that_clears_the_bar_is_recommended() -> None:
    planned = {BASELINE: 18, AGENT_LOW: 18, WORKFLOW_LOW: 18}
    results = setup_results(
        planned,
        runs(BASELINE, 18, cost="0.004")
        + runs(AGENT_LOW, 17, 1, cost="0.002")
        + runs(WORKFLOW_LOW, 17, 1, cost="0.001"),
        BAR,
        eliminates=True,
    )

    chosen = recommend(results)

    assert chosen is not None
    assert chosen.setup == WORKFLOW_LOW
    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)
    assert (
        "Recommended: workflow/low/3, the cheapest setup that clears bar/v1, "
        "at $0.00106 per completed mission." in lines
    )


def test_each_setup_has_one_line_with_its_scores_and_whether_it_cleared() -> None:
    results = setup_results(
        {BASELINE: 18, AGENT_LOW: 18},
        runs(BASELINE, 17, 1) + runs(AGENT_LOW, 0, 2),
        BAR,
        eliminates=True,
    )

    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)

    baseline = next(line for line in lines if line.startswith("agent/default/8"))
    for part in ("18/18", "0.94 (0.74 to 0.99)", "$0.00106", "8", "2.0s/2.0s", "cleared"):
        assert part in baseline
    assert "baseline" in baseline
    low = next(line for line in lines if line.startswith("agent/low/4"))
    assert "2/18" in low
    assert "none" in low
    assert "eliminated" in low
    assert "Bar: bar/v1: pass rate at least 0.9" in lines


def test_the_others_are_shown_against_the_baseline() -> None:
    results = setup_results(
        {BASELINE: 18, WORKFLOW_LOW: 18},
        runs(BASELINE, 18, cost="0.004") + runs(WORKFLOW_LOW, 17, 1, cost="0.001"),
        BAR,
        eliminates=True,
    )

    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)

    # 18 runs at $0.001 over 17 passes is $0.00106 a completed mission, against $0.004.
    assert "  workflow/low/3: pass rate -0.06, cost per completed mission -74%" in lines


def test_each_persona_has_its_own_scores_under_a_setup() -> None:
    results = setup_results(
        {WORKFLOW_LOW: 4},
        runs(WORKFLOW_LOW, 2, persona="careful/v1")
        + runs(WORKFLOW_LOW, 1, 1, persona="hurried/v1"),
        BAR,
        eliminates=True,
    )

    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)

    assert "  workflow/low/3: careful/v1 1.00 (2/2), hurried/v1 0.50 (1/2)" in lines


def test_with_none_clearing_it_names_the_best_pass_rate_and_recommends_nothing() -> None:
    results = setup_results(
        {BASELINE: 18, AGENT_LOW: 18},
        runs(BASELINE, 15, 3) + runs(AGENT_LOW, 0, 2),
        BAR,
        eliminates=True,
    )

    assert recommend(results) is None
    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)
    assert (
        "No setup clears bar/v1. The best pass rate is 0.83, by agent/default/8. "
        "Nothing is recommended." in lines
    )


def test_with_no_bar_it_says_so_and_recommends_nothing() -> None:
    results = setup_results({BASELINE: 18}, runs(BASELINE, 18), None, eliminates=True)

    assert results[0].status is SetupStatus.NOT_CHECKED
    assert recommend(results) is None
    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, None)
    assert "Bar: no bar set" in lines
    assert "No bar is set, so nothing is recommended." in lines


def test_an_unfinished_setup_is_shown_with_its_runs_and_not_recommended() -> None:
    results = setup_results(
        {WORKFLOW_LOW: 18, BASELINE: 18},
        runs(WORKFLOW_LOW, 3) + runs(BASELINE, 18, cost="0.004"),
        BAR,
        eliminates=True,
    )

    assert results[0].status is SetupStatus.UNFINISHED
    chosen = recommend(results)
    assert chosen is not None
    assert chosen.setup == BASELINE
    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)
    workflow = next(line for line in lines if line.startswith("workflow/low/3"))
    assert "3/18" in workflow
    assert "unfinished" in workflow


def test_a_batch_that_doesnt_eliminate_shows_a_failing_setup_as_below_the_bar() -> None:
    results = setup_results({BASELINE: 4}, runs(BASELINE, 2, 2), BAR, eliminates=False)

    assert results[0].status is SetupStatus.BELOW


def test_not_judged_runs_are_counted_on_the_setup_line() -> None:
    results = setup_results(
        {BASELINE: 18},
        runs(BASELINE, 17, 1, failed_as=Verdict.NOT_JUDGED),
        BAR,
        eliminates=True,
    )

    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)

    baseline = next(line for line in lines if line.startswith("agent/default/8"))
    assert "1 not judged" in baseline


def test_a_setup_with_no_runs_yet_is_listed() -> None:
    results = setup_results({BASELINE: 18, AGENT_LOW: 18}, runs(BASELINE, 18), BAR, eliminates=True)

    assert results[1].status is SetupStatus.NO_RUNS
    lines = report_lines("sweep-1", "groq:openai/gpt-oss-20b", results, BAR)
    low = next(line for line in lines if line.startswith("agent/low/4"))
    assert "0/18" in low
    assert "no runs" in low

"""Tests for what the dry run prints."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from feedgap.gateway.settings import GatewaySettings
from feedgap.swarm.plan import Estimate, Plan, RequestEstimate
from feedgap.swarm.report import dry_run_lines

PLAN = Plan(
    personas=("careful/v1",),
    missions=("slim-quiet-dishwasher",),
    repeats=1,
    runners=("agent",),
    prompt_id="shopper/v2",
    model="groq:openai/gpt-oss-20b",
    feed_fingerprint="abc",
)
SETTINGS = GatewaySettings(
    run_budget=Decimal("0.02"),
    batch_budget=Decimal("0.50"),
    rate_rpm=30,
    rate_tpm=8000,
    retries=3,
    max_wait_seconds=60,
    cache=True,
    cache_path=Path("cache.sqlite"),
)
REQUESTS = RequestEstimate(requests=8, measured_cells=0, cells=1)


def test_an_estimate_from_stored_runs_is_rounded_to_a_hundredth_of_a_cent() -> None:
    estimate = Estimate(total=Decimal("0.022203288"), from_stored_runs=5)

    lines = dry_run_lines(PLAN, estimate, SETTINGS, max_steps=8, requests=REQUESTS)

    assert "Estimate:    $0.0222: the mean cost of 5 stored runs on this model, per cell" in lines


def test_workflow_cells_count_at_most_three_calls_and_name_their_prompt() -> None:
    plan = replace(PLAN, runners=("agent", "workflow"))
    estimate = Estimate(total=Decimal("0.04"), from_stored_runs=0)

    lines = dry_run_lines(plan, estimate, SETTINGS, max_steps=8, requests=REQUESTS)

    assert "Prompt:      shopper/v2 (agent), workflow/v1 (workflow)" in lines
    assert (
        "Most calls:  11 (1 agent cell × at most 8 steps + 1 workflow cell × at most 3 calls)"
        in lines
    )


def test_an_agent_only_plan_keeps_the_short_lines() -> None:
    estimate = Estimate(total=Decimal("0.02"), from_stored_runs=0)

    lines = dry_run_lines(PLAN, estimate, SETTINGS, max_steps=8, requests=REQUESTS)

    assert "Prompt:      shopper/v2" in lines
    assert "Most calls:  8 (1 cell × at most 8 steps)" in lines


def test_a_workflow_only_plan_names_only_the_workflow_prompt() -> None:
    plan = replace(PLAN, runners=("workflow",))
    estimate = Estimate(total=Decimal("0.02"), from_stored_runs=0)

    lines = dry_run_lines(plan, estimate, SETTINGS, max_steps=8, requests=REQUESTS)

    assert "Prompt:      workflow/v1" in lines
    assert "Most calls:  3 (1 workflow cell × at most 3 calls)" in lines

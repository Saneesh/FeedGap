"""Tests for what the dry run prints."""

from decimal import Decimal
from pathlib import Path

from feedgap.gateway.settings import GatewaySettings
from feedgap.swarm.plan import Estimate, Plan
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


def test_an_estimate_from_stored_runs_is_rounded_to_a_hundredth_of_a_cent() -> None:
    estimate = Estimate(total=Decimal("0.022203288"), from_stored_runs=5)

    lines = dry_run_lines(PLAN, estimate, SETTINGS, max_steps=8)

    assert "Estimate:    $0.0222: the mean cost of 5 stored runs on this model, per cell" in lines

"""Tests for the dry run's request estimate and the days it needs on a daily request limit."""

from dataclasses import replace
from decimal import Decimal

from test_dry_run_report import PLAN, SETTINGS

from feedgap.swarm.plan import Estimate, days_needed, mean_calls, request_estimate
from feedgap.swarm.report import dry_run_lines

BOTH = replace(PLAN, personas=("careful/v1", "hurried/v1"), runners=("agent", "workflow"))


def test_mean_calls_are_per_runner_and_max_steps_and_an_unrecorded_limit_is_the_default() -> None:
    samples = [("agent", 8, 4), ("agent", None, 6), ("agent", 4, 3), ("workflow", None, 2)]

    assert mean_calls(samples) == {("agent", 8): 5.0, ("agent", 4): 3.0, ("workflow", 3): 2.0}


def test_requests_use_the_measured_mean_and_fall_back_to_the_step_limit() -> None:
    # Two agent cells at a measured 4.5 calls; two workflow cells unmeasured, at their 3 calls.
    estimate = request_estimate(BOTH.cells(), {("agent", 8): 4.5})

    assert (estimate.requests, estimate.measured_cells) == (15, 2)


def test_a_part_request_counts_as_a_whole_one() -> None:
    plan = replace(PLAN, personas=("careful/v1", "hurried/v1", "text_first/v1"))

    assert request_estimate(plan.cells(), {("agent", 8): 4.7}).requests == 15


def test_days_round_up() -> None:
    assert [days_needed(n, 100) for n in (1, 100, 101, 540)] == [1, 1, 2, 6]


def test_540_requests_at_100_a_day_is_about_6_days() -> None:
    estimate = Estimate(total=Decimal("0.36"), from_stored_runs=0)
    settings = replace(SETTINGS, rate_rpd=100)
    requests = request_estimate(BOTH.cells(), {})
    requests = replace(requests, requests=540)

    lines = dry_run_lines(PLAN, estimate, settings, max_steps=8, requests=requests)

    assert "Requests:    540 (step limits), about 6 days at 100 requests a day" in lines


def test_measured_requests_say_how_many_cells_were_measured() -> None:
    estimate = Estimate(total=Decimal("0.36"), from_stored_runs=0)
    requests = request_estimate(BOTH.cells(), {("agent", 8): 4.5})

    lines = dry_run_lines(BOTH, estimate, SETTINGS, max_steps=8, requests=requests)

    assert (
        "Requests:    15 (stored runs' mean calls for 2 of 4 cells, step limits for the rest), "
        "about 1 day at 100 requests a day"
    ) in lines

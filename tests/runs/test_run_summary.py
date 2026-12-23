"""Tests for the summary of a list of runs: counts, tokens, cost and call durations."""

from decimal import Decimal

from stored_runs import a_run, a_step, picked_run

from feedgap.runs.summary import cache_share_text, nearest_rank, summarise
from feedgap.shop.agent import Outcome

# Run a: three steps of 1.25, 2.5 and 1.25 seconds; cost 0.00047 + 0.0006 + 0.00012 = 0.00119.
RUN_A = picked_run("a")
# Run b: two steps of 4.0 and 0.5 seconds, 0.001 each, no reasoning or cache counts.
RUN_B = a_run(
    a_step(duration_seconds=4.0, cost=Decimal("0.001")),
    a_step(duration_seconds=0.5, cost=Decimal("0.001")),
    run_id="b",
    outcome=Outcome.PICKED,
)
# Run c: one failed step of 10 seconds with nothing reported, so no cost.
RUN_C = a_run(
    a_step(duration_seconds=10.0, input_tokens=None, output_tokens=None),
    run_id="c",
    outcome=Outcome.ERROR,
    error="APIError",
)


def test_three_runs_give_their_counts_tokens_and_cost() -> None:
    summary = summarise((RUN_A, RUN_B, RUN_C))

    assert summary is not None
    assert summary.runs == 3
    assert summary.outcomes == {
        Outcome.PICKED: 2,
        Outcome.NO_PICK: 0,
        Outcome.STEP_LIMIT: 0,
        Outcome.BUDGET: 0,
        Outcome.ERROR: 1,
    }
    assert summary.mean_steps == 2.0  # (3 + 2 + 1) / 3
    assert summary.input_tokens == 6000  # 3 × 1200 + 2 × 1200
    assert summary.output_tokens == 300  # 5 × 60
    assert summary.reasoning_tokens == 52  # 40 + 0 + 12
    assert summary.cache_read_tokens == 1000
    assert summary.cost == Decimal("0.00319")  # 0.00119 + 0.002
    assert summary.runs_without_cost == 1
    assert summary.cached_calls == 0


def test_call_durations_use_the_nearest_rank_method() -> None:
    summary = summarise((RUN_A, RUN_B, RUN_C))

    # Sorted: 0.5, 1.25, 1.25, 2.5, 4.0, 10.0. Median: position ⌈0.5 × 6⌉ = 3, which is 1.25.
    # 95th percentile: position ⌈0.95 × 6⌉ = 6, which is 10.0.
    assert summary is not None
    assert summary.median_call_seconds == 1.25
    assert summary.p95_call_seconds == 10.0
    assert summary.slowest_call_seconds == 10.0


def test_nearest_rank_on_twenty_values() -> None:
    values = [float(n) for n in range(20, 0, -1)]

    assert nearest_rank(values, 0.5) == 10.0  # position ⌈10⌉ = 10
    assert nearest_rank(values, 0.95) == 19.0  # position ⌈19⌉ = 19
    assert nearest_rank(values, 1.0) == 20.0


def test_runs_with_no_steps_have_no_call_durations() -> None:
    summary = summarise((a_run(outcome=Outcome.ERROR, error="no key"),))

    assert summary is not None
    assert summary.median_call_seconds is None
    assert summary.runs_without_cost == 1


def test_no_runs_give_an_empty_summary() -> None:
    assert summarise(()) is None


def test_nearest_rank_is_not_pushed_up_by_float_rounding() -> None:
    values = [float(n) for n in range(1, 101)]

    # In float, 0.07 × 100 is 7.000000000000001; the position must still be 7.
    assert nearest_rank(values, 0.07) == 7.0


def test_cached_calls_are_counted_over_every_run() -> None:
    cached = a_run(a_step(cached=True, attempts=0), a_step(cached=True, attempts=0), run_id="d")

    summary = summarise((RUN_A, cached))

    assert summary is not None
    assert summary.cached_calls == 2


def test_the_provider_cache_share_is_the_cached_part_of_the_input() -> None:
    run = a_run(
        a_step(input_tokens=3000, cache_read_tokens=1000),
        a_step(input_tokens=1000, cache_read_tokens=None),
    )

    assert cache_share_text(4000, 1000) == "25% of input tokens"
    summary = summarise((run,))
    assert summary is not None
    assert cache_share_text(summary.input_tokens, summary.cache_read_tokens) == (
        "25% of input tokens"
    )


def test_a_small_share_keeps_one_decimal_place() -> None:
    # The stored runs before design decision 15: 256 of 43,178 input tokens.
    assert cache_share_text(43178, 256) == "0.6% of input tokens"


def test_with_no_input_tokens_known_the_share_is_none() -> None:
    assert cache_share_text(0, 0) == "none"

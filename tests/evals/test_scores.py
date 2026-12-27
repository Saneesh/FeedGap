"""Setup scores (task 4.2): pass rate with its Wilson interval, cost per completed mission, calls
and latency, overall and per persona. The runs are prepared by hand; no model is called."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from feedgap.evals.scores import RunScore, passes, run_score, score, score_by_persona, wilson
from feedgap.losses.classify import Judgement, Verdict
from feedgap.losses.report import JudgedRun
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import Outcome, RunRecord, Step

START = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
PRICE = ModelPrice(input=Decimal("0.17"), cached_input=Decimal("0.085"), output=Decimal("0.36"))


def a_score(verdict: Verdict, cost: str = "0.001", **fields: object) -> RunScore:
    values: dict[str, object] = {
        "verdict": verdict,
        "cost": Decimal(cost),
        "calls": 3,
        "latency_seconds": 2.0,
        "persona_id": "careful/v1",
    } | fields
    return RunScore(**values)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("verdict", "passed"),
    [
        (Verdict.RIGHT_PICK, True),
        (Verdict.RIGHT_NO_PICK, True),
        (Verdict.WRONG_PICK, False),
        (Verdict.MISSED, False),
        (Verdict.NOT_JUDGED, False),
    ],
)
def test_only_the_right_outcome_passes(verdict: Verdict, passed: bool) -> None:
    assert passes(verdict) is passed


def test_not_judged_runs_fail_and_are_counted() -> None:
    scores = score(
        [
            a_score(Verdict.RIGHT_PICK),
            a_score(Verdict.WRONG_PICK),
            a_score(Verdict.MISSED),
            a_score(Verdict.NOT_JUDGED),
        ]
    )

    assert (scores.runs, scores.passed, scores.not_judged) == (4, 1, 1)


def test_3_passes_in_4_runs_costing_0_004() -> None:
    scores = score([a_score(Verdict.RIGHT_PICK)] * 3 + [a_score(Verdict.MISSED)])

    assert scores.pass_rate == 0.75
    # Worked by hand, with z = 1.96, p = 0.75, n = 4:
    #   centre = (p + z²/2n) / (1 + z²/n) = 1.2302 / 1.9604 = 0.6275
    #   half   = z × √(p(1 − p)/n + z²/4n²) / (1 + z²/n) = 1.96 × √0.1069 / 1.9604 = 0.3269
    # so the interval is 0.3006 to 0.9544.
    assert scores.interval.low == pytest.approx(0.3006, abs=0.0005)
    assert scores.interval.high == pytest.approx(0.9544, abs=0.0005)
    assert scores.cost == Decimal("0.004")
    assert scores.cost_per_completed is not None
    assert round(scores.cost_per_completed, 5) == Decimal("0.00133")


def test_no_passes_gives_no_cost_per_completed_mission() -> None:
    scores = score([a_score(Verdict.MISSED), a_score(Verdict.WRONG_PICK)])

    assert scores.passed == 0
    assert scores.cost_per_completed is None


def test_wilson_with_every_run_passing_reaches_1() -> None:
    interval = wilson(17, 18)

    assert interval.low == pytest.approx(0.742, abs=0.001)
    assert interval.high == pytest.approx(0.990, abs=0.001)
    assert wilson(18, 18).high == pytest.approx(1.0)


def test_median_calls_and_median_and_p95_latency() -> None:
    runs = [
        a_score(Verdict.RIGHT_PICK, calls=calls, latency_seconds=seconds)
        for calls, seconds in [(2, 1.0), (3, 2.0), (5, 3.0), (4, 10.0)]
    ]

    scores = score(runs)

    assert scores.median_calls == 3.5
    assert scores.median_latency_seconds == 2.5
    # Nearest rank: position ⌈0.95 × 4⌉ = 4 of the sorted latencies.
    assert scores.p95_latency_seconds == 10.0


def test_scores_per_persona() -> None:
    runs = [
        a_score(Verdict.RIGHT_PICK, persona_id="careful/v1"),
        a_score(Verdict.RIGHT_PICK, persona_id="hurried/v1"),
        a_score(Verdict.MISSED, persona_id="hurried/v1"),
        a_score(Verdict.RIGHT_PICK, persona_id=None),
    ]

    by_persona = score_by_persona(runs)

    assert list(by_persona) == ["careful/v1", "hurried/v1", "none"]
    assert by_persona["careful/v1"].pass_rate == 1.0
    assert by_persona["hurried/v1"].pass_rate == 0.5


# From a judged run: its cost, with a cached call counted at what it cost when first made.


def a_step(cost: str, *, cached: bool = False, seconds: float = 1.0) -> Step:
    return Step(
        reply_id="r",
        started_at=START,
        duration_seconds=seconds,
        finish_reason="tool_calls",
        text="",
        tool_calls=(),
        input_tokens=1000,
        output_tokens=100,
        reasoning_tokens=None,
        cache_read_tokens=None,
        cost=Decimal(cost),
        attempts=0 if cached else 1,
        rate_limit_wait_seconds=0.0,
        cached=cached,
    )


def judged(*steps: Step) -> JudgedRun:
    record = RunRecord(
        run_id="run-1",
        trace_id=None,
        mission_id="slim-quiet-dishwasher",
        provider="groq",
        model="openai/gpt-oss-20b",
        prompt_id="shopper/v2",
        prompt_fingerprint="0" * 64,
        tools_fingerprint="1" * 64,
        code_version="0.1.0",
        price_version="2026-12-22",
        started_at=START,
        outcome=Outcome.PICKED,
        pick=None,
        error=None,
        steps=steps,
        runner="agent",
        persona_id="careful/v1",
        persona_fingerprint=None,
        batch_id="b",
        repeat=1,
        merchant_id="demo",
        feed_fingerprint="f" * 64,
    )
    return JudgedRun(record, Judgement(verdict=Verdict.RIGHT_PICK))


def test_a_cached_call_counts_at_its_original_cost() -> None:
    # 1000 input tokens at $0.17 and 100 output at $0.36 per million: $0.000206.
    fresh = run_score(judged(a_step("0.000206")), PRICE)
    cached = run_score(judged(a_step("0", cached=True)), PRICE)

    assert fresh.cost == Decimal("0.000206")
    assert cached.cost == Decimal("0.000206")


def test_a_run_score_has_its_calls_latency_verdict_and_persona() -> None:
    result = run_score(judged(a_step("0.0001", seconds=1.5), a_step("0.0002", seconds=2.5)), PRICE)

    assert result.calls == 2
    assert result.latency_seconds == 4.0
    assert result.verdict is Verdict.RIGHT_PICK
    assert result.persona_id == "careful/v1"
    assert result.cost == Decimal("0.0003")


def test_an_unpriced_cached_call_leaves_the_cost_unknown() -> None:
    assert run_score(judged(a_step("0", cached=True)), None).cost is None

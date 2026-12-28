from decimal import Decimal

import pytest
from fix_fakes import GOOD, JOB, PRODUCT, answer, prices, roles

from feedgap.fix.loop import Outcome, run_fix_job
from feedgap.gateway.budget import RunBudget
from feedgap.gateway.gateway import Gateway
from feedgap.gateway.retry import RateLimited
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


def test_a_fixer_call_that_raises_ends_the_job_error_naming_it() -> None:
    fixer, critic, _, _ = roles([RuntimeError("connection reset")], [])

    result = run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic)

    assert result.outcome is Outcome.ERROR
    assert result.error == "RuntimeError: connection reset"
    assert result.claim is None


def test_a_critic_call_that_raises_ends_the_job_error_keeping_the_fixer_call() -> None:
    fixer, critic, _, _ = roles([answer(GOOD)], [RuntimeError("timeout")])

    result = run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic)

    assert result.outcome is Outcome.ERROR
    assert result.error == "RuntimeError: timeout"
    (only,) = result.rounds
    assert [call.role for call in only.calls] == ["fixer"]


def test_a_run_budget_that_would_be_passed_ends_the_job_before_the_call() -> None:
    fixer, critic, fixer_model, _ = roles([answer(GOOD)], [])
    gateway = Gateway(budget=RunBudget(Decimal("0.0000001")))

    result = run_fix_job(
        JOB, PRODUCT, PACK, fixer=fixer, critic=critic, gateway=gateway, prices=prices()
    )

    assert result.outcome is Outcome.ERROR
    assert result.error is not None
    assert "FEEDGAP_RUN_BUDGET" in result.error
    assert fixer_model.received == []


def test_a_daily_rate_limit_is_raised_to_stop_the_whole_run() -> None:
    fixer, critic, _, _ = roles([RateLimited(864, "429 too many requests")], [])

    with pytest.raises(RateLimited):
        run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic)

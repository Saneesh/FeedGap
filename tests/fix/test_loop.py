from decimal import Decimal

from fix_fakes import DEPTH, GOOD, JOB, NOT_FOUND, PRODUCT, answer, roles, verdict
from langchain_core.messages import AIMessage, BaseMessage

from feedgap.fix.claim import Claim
from feedgap.fix.loop import JobResult, Outcome, run_fix_job
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


Script = list[AIMessage | Exception]


def run(fixer: Script, critic: Script) -> tuple[JobResult, int, int, list[list[BaseMessage]]]:
    fixer_role, critic_role, fixer_model, critic_model = roles(fixer, critic)
    result = run_fix_job(JOB, PRODUCT, PACK, fixer=fixer_role, critic=critic_role)
    return result, len(fixer_model.received), len(critic_model.received), fixer_model.received


def test_accepted_in_round_one_is_proposed_after_two_calls() -> None:
    result, fixer_calls, critic_calls, _ = run([answer(GOOD)], [verdict(True)])

    assert result.outcome is Outcome.PROPOSED
    assert (fixer_calls, critic_calls) == (1, 1)
    assert result.claim == Claim(
        value=Decimal("565"), unit="mm", source="description", quote="W565×H870×D600mm"
    )
    (only,) = result.rounds
    assert [call.role for call in only.calls] == ["fixer", "critic"]


def test_not_found_in_round_one_ends_after_one_call_with_no_critic() -> None:
    result, fixer_calls, critic_calls, _ = run([answer(NOT_FOUND)], [])

    assert result.outcome is Outcome.NOT_FOUND
    assert (fixer_calls, critic_calls) == (1, 0)
    assert result.claim is None


def test_a_failed_check_then_an_accepted_round_two_is_proposed_after_three_calls() -> None:
    result, fixer_calls, critic_calls, received = run(
        [answer(DEPTH), answer(GOOD)], [verdict(True)]
    )

    assert result.outcome is Outcome.PROPOSED
    assert (fixer_calls, critic_calls) == (2, 1)
    assert "The quote gives 600 mm as the depth, not the width." in str(received[1][-1].content)
    first, second = result.rounds
    assert first.check is not None
    assert not first.check.passed
    assert [call.role for call in first.calls] == ["fixer"]
    assert second.verdict is not None
    assert second.verdict.accept


def test_two_rejects_end_rejected_after_four_calls() -> None:
    result, fixer_calls, critic_calls, received = run(
        [answer(GOOD), answer(GOOD)],
        [verdict(False, "W565 is the cavity, not the product."), verdict(False, "Still no.")],
    )

    assert result.outcome is Outcome.REJECTED
    assert (fixer_calls, critic_calls) == (2, 2)
    assert "W565 is the cavity, not the product." in str(received[1][-1].content)
    assert len(result.rounds) == 2


def test_two_failed_checks_end_rejected_with_no_third_round() -> None:
    result, fixer_calls, critic_calls, _ = run([answer(DEPTH), answer(DEPTH)], [])

    assert result.outcome is Outcome.REJECTED
    assert (fixer_calls, critic_calls) == (2, 0)


def test_not_found_in_round_two_ends_not_found() -> None:
    result, fixer_calls, critic_calls, _ = run(
        [answer(GOOD), answer(NOT_FOUND)], [verdict(False, "No.")]
    )

    assert result.outcome is Outcome.NOT_FOUND
    assert (fixer_calls, critic_calls) == (2, 1)


def test_an_unreadable_answer_fails_the_check_and_gets_a_second_round() -> None:
    result, fixer_calls, _, received = run([answer({"found": True}), answer(NOT_FOUND)], [])

    assert result.outcome is Outcome.NOT_FOUND
    assert fixer_calls == 2
    assert "a found answer needs a value" in str(received[1][-1].content)
    assert result.rounds[0].check is not None
    assert not result.rounds[0].check.passed

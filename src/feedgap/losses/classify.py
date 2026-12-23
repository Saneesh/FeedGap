"""A run's verdict, from the answer key's true values.

`judge` is a pure function: a run record, its mission and the truth in, a verdict out. It calls no
model, so the same record always gets the same verdict. Relevance is stage 4's: a product is
relevant when its true values meet every requirement of the mission.
"""

from dataclasses import dataclass
from enum import StrEnum

from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.missions import Mission


class Verdict(StrEnum):
    """How a run did against the truth."""

    RIGHT_PICK = "right_pick"  # it picked a relevant product
    WRONG_PICK = "wrong_pick"  # it picked a product that isn't relevant
    MISSED = "missed"  # it picked nothing while a relevant product existed
    RIGHT_NO_PICK = "right_no_pick"  # it picked nothing and no product was relevant
    NOT_JUDGED = "not_judged"  # it ended in an error, so it says nothing about the feed


@dataclass(frozen=True)
class Judgement:
    """A run's verdict."""

    verdict: Verdict


def judge(record: RunRecord, mission: Mission, truth: Truth) -> Judgement:
    """The verdict of `record`, a run of `mission`, against `truth`.

    A run that stopped at the step limit or the budget cap picked nothing, and is judged as such:
    the customer who sent it got no product either way.
    """
    if record.outcome is Outcome.ERROR:
        return Judgement(Verdict.NOT_JUDGED)
    picked = picked_id(record)
    if picked is not None:
        relevant = truth.is_relevant(picked, mission)
        return Judgement(Verdict.RIGHT_PICK if relevant else Verdict.WRONG_PICK)
    if truth.relevant_ids(mission):
        return Judgement(Verdict.MISSED)
    return Judgement(Verdict.RIGHT_NO_PICK)


def picked_id(record: RunRecord) -> str | None:
    """The product the run picked, or None when it picked none."""
    if record.outcome is not Outcome.PICKED or record.pick is None:
        return None
    return record.pick.product_id

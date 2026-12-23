"""A run's verdict and each product's loss class, from the answer key's true values.

`judge` is a pure function: a run record, its mission and the truth in, a judgement out. It calls no
model, so the same record always gets the same judgement. Relevance is stage 4's: a product is
relevant when its true values meet every requirement of the mission. A fact is hidden when the
answer key has a problem for it and the feed's value isn't the true one.
"""

from dataclasses import dataclass
from enum import StrEnum

from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.missions import Mission
from feedgap.synth.plant import ProblemKind


class Verdict(StrEnum):
    """How a run did against the truth."""

    RIGHT_PICK = "right_pick"  # it picked a relevant product
    WRONG_PICK = "wrong_pick"  # it picked a product that isn't relevant
    MISSED = "missed"  # it picked nothing while a relevant product existed
    RIGHT_NO_PICK = "right_no_pick"  # it picked nothing and no product was relevant
    NOT_JUDGED = "not_judged"  # it ended in an error, so it says nothing about the feed


class LossClass(StrEnum):
    """Why a product in the mission's category was or wasn't the pick."""

    WON = "won"  # the relevant product the run picked
    CONFLICT = "conflict"  # relevant, but the feed states a required fact wrongly against its text
    DATA_LOSS = "data_loss"  # relevant, but the feed hides a required fact in another way
    FAIR_LOSS = "fair_loss"  # relevant and fully described; the run picked another relevant one
    SHOPPER_MISS = "shopper_miss"  # relevant and fully described; the run picked no relevant one
    GENUINE_MISFIT = "genuine_misfit"  # not relevant: a correct shopper passes it over


@dataclass(frozen=True)
class ProductLoss:
    """One product's class in a run, with the required facts the feed hides and how."""

    product_id: str
    loss: LossClass
    hidden: tuple[tuple[str, ProblemKind], ...]


@dataclass(frozen=True)
class Judgement:
    """A run's verdict, and the class of each product in its mission's category, by ID.

    `losses` is empty for a run that isn't judged.
    """

    verdict: Verdict
    losses: tuple[ProductLoss, ...] = ()

    def loss_of(self, product_id: str) -> LossClass | None:
        """The class of one product, or None when it has none in this run."""
        return next((loss.loss for loss in self.losses if loss.product_id == product_id), None)


def judge(record: RunRecord, mission: Mission, truth: Truth) -> Judgement:
    """The verdict of `record`, a run of `mission`, and each product's class, against `truth`.

    A run that stopped at the step limit or the budget cap picked nothing, and is judged as such:
    the customer who sent it got no product either way.
    """
    if record.outcome is Outcome.ERROR:
        return Judgement(Verdict.NOT_JUDGED)
    picked = picked_id(record)
    relevant = set(truth.relevant_ids(mission))
    won = picked in relevant
    losses = tuple(
        _loss(product_id, mission, truth, relevant, picked=picked, won=won)
        for product_id in sorted(truth.categories)
        if truth.categories[product_id] == mission.category
    )
    return Judgement(_verdict(picked, won=won, any_relevant=bool(relevant)), losses)


def picked_id(record: RunRecord) -> str | None:
    """The product the run picked, or None when it picked none."""
    if record.outcome is not Outcome.PICKED or record.pick is None:
        return None
    return record.pick.product_id


def _verdict(picked: str | None, *, won: bool, any_relevant: bool) -> Verdict:
    if picked is not None:
        return Verdict.RIGHT_PICK if won else Verdict.WRONG_PICK
    return Verdict.MISSED if any_relevant else Verdict.RIGHT_NO_PICK


def _loss(
    product_id: str,
    mission: Mission,
    truth: Truth,
    relevant: set[str],
    *,
    picked: str | None,
    won: bool,
) -> ProductLoss:
    hidden = _hidden(product_id, mission, truth)
    return ProductLoss(product_id, _class(product_id, hidden, relevant, picked, won=won), hidden)


def _class(
    product_id: str,
    hidden: tuple[tuple[str, ProblemKind], ...],
    relevant: set[str],
    picked: str | None,
    *,
    won: bool,
) -> LossClass:
    if product_id not in relevant:
        return LossClass.GENUINE_MISFIT
    if product_id == picked:
        return LossClass.WON
    kinds = {kind for _, kind in hidden}
    # A conflict comes first: the merchant must say which value is right before anything is fixed.
    if ProblemKind.CONFLICT in kinds:
        return LossClass.CONFLICT
    if kinds:
        return LossClass.DATA_LOSS
    return LossClass.FAIR_LOSS if won else LossClass.SHOPPER_MISS


def _hidden(product_id: str, mission: Mission, truth: Truth) -> tuple[tuple[str, ProblemKind], ...]:
    """The fields `mission` requires whose feed value hides the truth, with the problem kind."""
    return tuple(
        (condition.field, kind)
        for condition in mission.requirements
        if (kind := truth.hidden.get((product_id, condition.field))) is not None
    )

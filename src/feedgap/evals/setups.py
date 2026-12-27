"""The eval set: the personas, missions and repeats every shopper setup is measured on.

An eval set is like a fixed exam. Every setup (runner, reasoning effort, step limit) sits the same
one, on a clean feed, so their scores can be compared. On a clean feed the feed hides nothing, so a
failed run is the shopper's fault, not the feed's.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.retrieval.truth import Truth
from feedgap.shop.missions import Mission
from feedgap.swarm.plan import PlanError, choose_missions, choose_personas
from feedgap.synth.answer_key import FORMAT_VERSION, AnswerKey


class EvalSetError(Exception):
    """The eval set can't be built: an unknown name, or a mission no product fits."""


@dataclass(frozen=True)
class EvalSet:
    """The personas × missions × repeats that each setup runs. `None` is a run with no persona."""

    personas: tuple[str | None, ...]
    missions: tuple[str, ...]
    repeats: int

    @property
    def cell_count(self) -> int:
        """How many runs one setup makes on this eval set."""
        return len(self.personas) * len(self.missions) * self.repeats


def clean_truth(products: Iterable[Product], packs: Mapping[str, CategoryPack]) -> Truth:
    """Stage 4's truth for a clean feed: an answer key with no problems, so every true value is
    the feed's own. Built in memory, so the CI gate needs no answer key file."""
    listed = tuple(products)
    key = AnswerKey(format_version=FORMAT_VERSION, seed=0, product_count=len(listed), problems=())
    return Truth.of(listed, key, packs)


def build_eval_set(
    missions: Mapping[str, Mission],
    truth: Truth,
    known_personas: Sequence[str],
    *,
    personas: str | None = None,
    missions_text: str = "core",
    repeats: int = 1,
) -> EvalSet:
    """The eval set the options name: every persona, the core missions and 1 repeat by default.

    `personas` and `missions_text` are read as `feedgap swarm` reads `--personas` and `--missions`.
    A mission with no relevant product under `truth` is refused before any model call: no setup
    could pass it, so it would only lower every score alike and cost money.
    """
    if repeats < 1:
        raise EvalSetError(f"Repeats must be at least 1, got {repeats}.")
    try:
        chosen_personas = choose_personas(personas, known_personas)
        chosen_missions = choose_missions(missions_text, missions)
    except PlanError as error:
        raise EvalSetError(str(error)) from None
    unfit = [mission for mission in chosen_missions if not truth.relevant_ids(missions[mission])]
    if unfit:
        raise EvalSetError(
            f"No product on the feed fits {', '.join(unfit)}, so no setup could pass it. "
            "Choose other missions, or check the feed is the clean one."
        )
    return EvalSet(personas=chosen_personas, missions=chosen_missions, repeats=repeats)

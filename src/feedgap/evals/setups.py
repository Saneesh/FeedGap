"""Shopper setups, the grid a sweep compares, and the eval set every setup is measured on.

A setup is one way to run the shopper: a runner, a reasoning effort and a step limit, with the
model and prompt held fixed. Its ID reads `runner/effort/max-steps`, such as `agent/low/4`.

An eval set is like a fixed exam. Every setup (runner, reasoning effort, step limit) sits the same
one, on a clean feed, so their scores can be compared. On a clean feed the feed hides nothing, so a
failed run is the shopper's fault, not the feed's.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.retrieval.truth import Truth
from feedgap.shop.agent import DEFAULT_MAX_STEPS
from feedgap.shop.missions import Mission
from feedgap.shop.workflow import WORKFLOW_MAX_CALLS
from feedgap.swarm.plan import PlanError, choose_missions, choose_personas
from feedgap.synth.answer_key import FORMAT_VERSION, AnswerKey

# How an unset reasoning effort is written in IDs and plans: none is sent, so the provider's own
# default applies.
DEFAULT_EFFORT_NAME = "default"


@dataclass(frozen=True)
class Setup:
    """One shopper setup. `effort` is None when none is sent. Build it with `Setup.of`."""

    runner: str
    effort: str | None
    max_steps: int

    @classmethod
    def of(cls, runner: str, effort: str | None, max_steps: int) -> "Setup":
        """The setup, with a workflow's step limit set to its fixed calls whatever is given."""
        steps = WORKFLOW_MAX_CALLS if runner == "workflow" else max_steps
        return cls(runner=runner, effort=effort, max_steps=steps)

    @property
    def id(self) -> str:
        """`runner/effort/max-steps`, such as `agent/low/4` or `workflow/default/3`."""
        return f"{self.runner}/{self.effort or DEFAULT_EFFORT_NAME}/{self.max_steps}"

    @property
    def is_baseline(self) -> bool:
        """True for today's defaults: the agent, no effort, the default step limit."""
        return self == Setup.of("agent", None, DEFAULT_MAX_STEPS)


@dataclass(frozen=True)
class Grid:
    """The setups a sweep compares: runners × efforts × max steps. An effort of None is none."""

    runners: tuple[str, ...]
    efforts: tuple[str | None, ...]
    max_steps: tuple[int, ...]

    def setups(self) -> tuple[Setup, ...]:
        """Every setup of the grid, runner by runner, then effort and max steps, each once."""
        setups = [
            Setup.of(runner, effort, steps)
            for runner in self.runners
            for effort in self.efforts
            for steps in self.max_steps
        ]
        # `dict.fromkeys` drops repeats and keeps the first order: a workflow setup repeats once
        # per max steps, since its steps are fixed.
        return tuple(dict.fromkeys(setups))


# The default sweep: the agent at each effort with 4 and 8 steps, and the workflow at each effort.
DEFAULT_GRID = Grid(
    runners=("agent", "workflow"), efforts=("low", "medium", "high"), max_steps=(4, 8)
)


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

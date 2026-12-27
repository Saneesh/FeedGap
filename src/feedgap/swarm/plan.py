"""The batch plan: one cell per persona, mission, repeat and setup (runner, effort, max steps).

A cell is one shopper run to make. The plan is what a batch is asked to do, kept on the batch in
the run store, so `feedgap swarm resume` can work out which cells still have no run.
"""

import itertools
import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from feedgap.shop.agent import DEFAULT_MAX_STEPS
from feedgap.shop.missions import Mission
from feedgap.shop.workflow import WORKFLOW_MAX_CALLS

# The two ways a shopper can run: the tool-calling agent loop, or the fixed workflow (stage 5,
# group 6).
RUNNERS = ("agent", "workflow")

# How a plan writes an unset reasoning effort: none is sent, so the provider's default applies.
DEFAULT_EFFORT_NAME = "default"


class PlanError(Exception):
    """A plan option names something that doesn't exist."""


@dataclass(frozen=True)
class Cell:
    """One run to make. `persona_id` is None for a run with no persona; `effort` is None when the
    run sends none. A workflow cell's `max_steps` is always its fixed calls, whatever is given, so
    two workflow cells that differ only there are the same cell."""

    persona_id: str | None
    mission_id: str
    repeat: int
    runner: str
    effort: str | None = None
    max_steps: int = DEFAULT_MAX_STEPS

    def __post_init__(self) -> None:
        if self.runner == "workflow" and self.max_steps != WORKFLOW_MAX_CALLS:
            # A frozen dataclass refuses `self.max_steps = ...`; `object.__setattr__` is the
            # documented way to set a field while the object is being built.
            object.__setattr__(self, "max_steps", WORKFLOW_MAX_CALLS)

    def label(self) -> str:
        """How a progress line names the cell: `careful/v1 slim-quiet-dishwasher #1 agent`, or
        `... #1 agent/low/4` when its effort or step limit isn't the runner's default."""
        runner = self.runner
        default_steps = WORKFLOW_MAX_CALLS if runner == "workflow" else DEFAULT_MAX_STEPS
        if self.effort is not None or self.max_steps != default_steps:
            runner = f"{runner}/{self.effort or DEFAULT_EFFORT_NAME}/{self.max_steps}"
        return f"{self.persona_id or 'none'} {self.mission_id} #{self.repeat} {runner}"


@dataclass(frozen=True)
class Plan:
    """What a batch runs, and with what: every cell comes from the personas, missions, repeats,
    runners, efforts and max steps.

    `model` is `provider:model ID`. The prompt, model and feed are part of the plan so that a
    resumed batch can refuse to mix runs made with something else. An effort of None sends none.
    Workflow cells take no max steps from the plan: their steps are fixed.
    """

    personas: tuple[str | None, ...]
    missions: tuple[str, ...]
    repeats: int
    runners: tuple[str, ...]
    prompt_id: str
    model: str
    feed_fingerprint: str
    efforts: tuple[str | None, ...] = (None,)
    max_steps: tuple[int, ...] = (DEFAULT_MAX_STEPS,)
    # True for a sweep: a setup whose failures put the quality bar out of reach is eliminated.
    eliminates: bool = False

    def cells(self) -> tuple[Cell, ...]:
        """Every cell, persona by persona, then mission, repeat, runner, effort and max steps."""
        # `itertools.product` gives every combination, as nested for-loops would. A workflow cell
        # repeats once per max steps, all with its fixed steps; `dict.fromkeys` keeps the first.
        cells = (
            Cell(persona, mission, repeat, runner, effort, steps)
            for persona, mission, repeat, runner, effort, steps in itertools.product(
                self.personas,
                self.missions,
                range(1, self.repeats + 1),
                self.runners,
                self.efforts,
                self.max_steps,
            )
        )
        return tuple(dict.fromkeys(cells))

    def to_mapping(self) -> dict[str, Any]:
        """The plan as JSON-ready data, for the batch record."""
        return {
            "personas": list(self.personas),
            "missions": list(self.missions),
            "repeats": self.repeats,
            "runners": list(self.runners),
            "prompt_id": self.prompt_id,
            "model": self.model,
            "feed_fingerprint": self.feed_fingerprint,
            "efforts": [effort or DEFAULT_EFFORT_NAME for effort in self.efforts],
            "max_steps": list(self.max_steps),
            "eliminates": self.eliminates,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "Plan":
        """The plan `to_mapping` gave, read back from a batch record.

        A plan saved by stage 5 has no efforts or max steps: it reads as no effort and 8 steps,
        which is what its runs used, so its batch resumes unchanged.
        """
        efforts = data.get("efforts", [DEFAULT_EFFORT_NAME])
        return cls(
            personas=tuple(data["personas"]),
            missions=tuple(data["missions"]),
            repeats=int(data["repeats"]),
            runners=tuple(data["runners"]),
            prompt_id=str(data["prompt_id"]),
            model=str(data["model"]),
            feed_fingerprint=str(data["feed_fingerprint"]),
            efforts=tuple(
                None if effort == DEFAULT_EFFORT_NAME else str(effort) for effort in efforts
            ),
            max_steps=tuple(int(steps) for steps in data.get("max_steps", [DEFAULT_MAX_STEPS])),
            eliminates=bool(data.get("eliminates", False)),
        )


def choose_personas(text: str | None, known: Sequence[str]) -> tuple[str | None, ...]:
    """The personas `--personas` names (comma-separated), or every known one when it's not given.

    With no persona folders at all, the plan has one persona: none.
    """
    if text is None:
        return tuple(known) or (None,)
    chosen = _items(text)
    unknown = [persona for persona in chosen if persona not in known]
    if unknown:
        listed = ", ".join(known) if known else "none"
        raise PlanError(f"Unknown persona: {', '.join(unknown)}. Personas: {listed}.")
    return chosen


def choose_missions(text: str, missions: Mapping[str, Mission]) -> tuple[str, ...]:
    """The missions `--missions` names: `core`, `all`, or a comma-separated list of mission IDs."""
    if text == "core":
        return tuple(mission.id for mission in missions.values() if mission.core)
    if text == "all":
        return tuple(missions)
    chosen = _items(text)
    unknown = [mission for mission in chosen if mission not in missions]
    if unknown:
        raise PlanError(
            f"Unknown mission: {', '.join(unknown)}. Give core, all, or mission IDs from "
            "`feedgap shop --help`."
        )
    return chosen


@dataclass(frozen=True)
class FeedMissions:
    """The chosen missions split by the feed: those to run, and those skipped for their category.

    `missing_categories` are the skipped missions' categories, none of which the feed has.
    """

    kept: tuple[str, ...]
    skipped: tuple[str, ...]
    missing_categories: tuple[str, ...]


def follow_feed(
    chosen: Sequence[str],
    missions: Mapping[str, Mission],
    feed_categories: Collection[str],
    *,
    named: bool,
) -> FeedMissions:
    """Keep the chosen missions whose category has products in the feed.

    A mission searches one category, so on a feed without it its runs can only fail and cost money.
    `named` is True when the user listed the missions; then a mission of a missing category is an
    error, because it was asked for. With `core` or `all` it is skipped instead.
    """
    kept = tuple(mission for mission in chosen if missions[mission].category in feed_categories)
    skipped = tuple(mission for mission in chosen if mission not in kept)
    # `dict.fromkeys` keeps each category once, in the order first met.
    missing = tuple(dict.fromkeys(missions[mission].category for mission in skipped))
    if named and skipped:
        raise PlanError(
            f"The feed has no {categories_text(missing)} products, so it can't run "
            f"{', '.join(skipped)}."
        )
    if not kept:
        raise PlanError(
            "The plan has no mission left: the feed has no products in any chosen mission's "
            f"category ({', '.join(missing) or 'none'})."
        )
    return FeedMissions(kept=kept, skipped=skipped, missing_categories=missing)


def categories_text(categories: Sequence[str]) -> str:
    """Categories in words, joined with "or": `refrigerator or washing machine`."""
    return " or ".join(category.replace("_", " ") for category in categories)


def choose_runners(text: str) -> tuple[str, ...]:
    """The runners `--runner` names: `agent`, `workflow` or `both`."""
    if text == "both":
        return RUNNERS
    if text in RUNNERS:
        return (text,)
    raise PlanError(f"Unknown runner {text!r}. Give agent, workflow or both.")


def _items(text: str) -> tuple[str, ...]:
    """The comma-separated items of `text`, without spaces or empty items."""
    return tuple(item.strip() for item in text.split(",") if item.strip())


@dataclass(frozen=True)
class Estimate:
    """What a batch may cost. `total` is None for an unpriced model.

    `from_stored_runs` is how many stored runs the mean came from; 0 means the total is the run cap
    per cell, an upper bound.
    """

    total: Decimal | None
    from_stored_runs: int


def dry_run_estimate(
    cells: int, *, stored_costs: Sequence[Decimal], run_cap: Decimal | None
) -> Estimate:
    """The batch's estimated cost: the mean cost of stored runs on the model, times the cells.

    Without stored runs it is the run cap times the cells, the most the batch could cost. `run_cap`
    is None for an unpriced model, which has no estimate.
    """
    if run_cap is None:
        return Estimate(total=None, from_stored_runs=0)
    if not stored_costs:
        return Estimate(total=run_cap * cells, from_stored_runs=0)
    mean = sum(stored_costs, Decimal(0)) / len(stored_costs)
    return Estimate(total=mean * cells, from_stored_runs=len(stored_costs))


# A setup's calls are keyed by runner and step limit: the effort barely changes how many calls a
# run makes, and keying by it too would leave most setups unmeasured.
CallsKey = tuple[str, int]


@dataclass(frozen=True)
class RequestEstimate:
    """How many model requests a batch may make. `measured_cells` is how many cells the store's mean
    calls estimated; the rest count their step limit, the most they could make."""

    requests: int
    measured_cells: int
    cells: int


def mean_calls(samples: Iterable[tuple[str, int | None, int]]) -> dict[CallsKey, float]:
    """The mean calls per run for each runner and step limit, from `(runner, max steps, calls)` of
    stored runs. A run saved before stage 6 recorded no step limit: it ran with the default."""
    totals: dict[CallsKey, list[int]] = {}
    for runner, max_steps, calls in samples:
        steps = WORKFLOW_MAX_CALLS if runner == "workflow" else (max_steps or DEFAULT_MAX_STEPS)
        totals.setdefault((runner, steps), []).append(calls)
    return {key: sum(calls) / len(calls) for key, calls in totals.items()}


def request_estimate(cells: Sequence[Cell], means: Mapping[CallsKey, float]) -> RequestEstimate:
    """Each cell's measured mean calls, or its step limit when its setup has no stored runs. A part
    request counts as a whole one, so the estimate never comes out low by rounding."""
    measured = [means[key] for key in ((c.runner, c.max_steps) for c in cells) if key in means]
    unmeasured = sum(c.max_steps for c in cells if (c.runner, c.max_steps) not in means)
    # Means are floats, whose sums can land a hair above a whole number (14.000000000000002):
    # rounding first keeps that hair from adding a request.
    return RequestEstimate(
        requests=math.ceil(round(sum(measured) + unmeasured, 6)),
        measured_cells=len(measured),
        cells=len(cells),
    )


def days_needed(requests: int, requests_a_day: int) -> int:
    """The days `requests` need at `requests_a_day`; a part day counts as a whole one."""
    return max(1, math.ceil(requests / requests_a_day))

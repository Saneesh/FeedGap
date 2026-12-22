"""The batch plan: one cell per persona, mission, repeat and runner.

A cell is one shopper run to make. The plan is what a batch is asked to do, kept on the batch in
the run store, so `feedgap swarm resume` can work out which cells still have no run.
"""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from feedgap.shop.missions import Mission

# The two ways a shopper can run: the tool-calling agent loop, or the fixed workflow (stage 5,
# group 6).
RUNNERS = ("agent", "workflow")


class PlanError(Exception):
    """A plan option names something that doesn't exist."""


@dataclass(frozen=True)
class Cell:
    """One run to make. `persona_id` is None for a run with no persona."""

    persona_id: str | None
    mission_id: str
    repeat: int
    runner: str

    def label(self) -> str:
        """How a progress line names the cell: `careful/v1 slim-quiet-dishwasher #1 agent`."""
        return f"{self.persona_id or 'none'} {self.mission_id} #{self.repeat} {self.runner}"


@dataclass(frozen=True)
class Plan:
    """What a batch runs, and with what: every cell comes from the first four fields.

    `model` is `provider:model ID`. The prompt, model and feed are part of the plan so that a
    resumed batch can refuse to mix runs made with something else.
    """

    personas: tuple[str | None, ...]
    missions: tuple[str, ...]
    repeats: int
    runners: tuple[str, ...]
    prompt_id: str
    model: str
    feed_fingerprint: str

    def cells(self) -> tuple[Cell, ...]:
        """Every cell, persona by persona, then mission, repeat and runner."""
        # `itertools.product` gives every combination, as nested for-loops would.
        return tuple(
            Cell(persona, mission, repeat, runner)
            for persona, mission, repeat, runner in itertools.product(
                self.personas, self.missions, range(1, self.repeats + 1), self.runners
            )
        )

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
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "Plan":
        """The plan `to_mapping` gave, read back from a batch record."""
        return cls(
            personas=tuple(data["personas"]),
            missions=tuple(data["missions"]),
            repeats=int(data["repeats"]),
            runners=tuple(data["runners"]),
            prompt_id=str(data["prompt_id"]),
            model=str(data["model"]),
            feed_fingerprint=str(data["feed_fingerprint"]),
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

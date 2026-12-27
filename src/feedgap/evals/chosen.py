"""The chosen setup: the shopper setup the human picked from an evals report, and its scores.

The file is what CI's gate holds the shopper to: the chosen setup must keep clearing the bar, at
no more than its measured cost per completed mission plus a tolerance. Only `feedgap evals choose`
writes it, so a change in what CI enforces is always a reviewed commit, never a side effect of a
report run.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from feedgap.evals.bar import QualityBar
from feedgap.evals.report import SetupResult, SetupStatus
from feedgap.evals.setups import Setup
from feedgap.shop.workflow import WORKFLOW_PROMPT_ID

# The cost per completed mission may rise this much over the chosen one before the gate fails.
DEFAULT_COST_TOLERANCE = 0.10


class ChoiceError(Exception):
    """The setup can't be chosen: not in the batch, no bar, or it didn't clear the bar."""


class ChosenSetupSpec(BaseModel):
    """What the shopper runs with: runner, reasoning effort (None sends none), step limit,
    prompt version and model."""

    # `frozen` makes instances read-only; `extra="forbid"` refuses a file with unknown keys.
    model_config = ConfigDict(frozen=True, extra="forbid")

    runner: str
    effort: str | None
    max_steps: int
    prompt_id: str
    model: str

    @property
    def id(self) -> str:
        """The setup's ID, such as `workflow/low/3`."""
        return Setup.of(self.runner, self.effort, self.max_steps).id


class ChosenEvalSet(BaseModel):
    """The runs the setup was measured on: personas (None for a run with no persona) × missions ×
    repeats. Kept in the file, since CI has no run store to read the batch's plan from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    personas: tuple[str | None, ...]
    missions: tuple[str, ...]
    repeats: int = Field(ge=1)


class ChosenScores(BaseModel):
    """The scores the setup had in the batch it was chosen from. Latencies are in seconds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runs: int
    passed: int
    pass_rate: float
    interval_low: float
    interval_high: float
    # pydantic writes a `Decimal` to JSON as text, so the cost keeps every digit.
    cost_per_completed: Decimal
    median_calls: float
    median_latency_seconds: float
    p95_latency_seconds: float


class ChosenSetup(BaseModel):
    """The chosen setup file: the setup, its scores, the bar it cleared, the batch it came from
    with its eval set and clean feed's fingerprint, and how far the cost per completed mission
    may rise."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    setup: ChosenSetupSpec
    scores: ChosenScores
    eval_set: ChosenEvalSet
    feed_fingerprint: str
    bar_id: str
    batch_id: str
    cost_tolerance: float = Field(ge=0)
    chosen_on: date


def chosen_path() -> Path:
    """Where the chosen setup file lives, inside the package, so CI reads the committed file."""
    return Path(str(files("feedgap.evals") / "data" / "chosen_setup.json"))


def choose(
    results: Sequence[SetupResult],
    setup_id: str,
    bar: QualityBar | None,
    *,
    batch_id: str,
    prompt_id: str,
    model: str,
    eval_set: ChosenEvalSet,
    feed_fingerprint: str,
    cost_tolerance: float = DEFAULT_COST_TOLERANCE,
    today: date | None = None,
) -> ChosenSetup:
    """The chosen setup for `setup_id` in a batch's `results`. `prompt_id` is the agent's prompt;
    a workflow setup runs the workflow's own. `eval_set` and `feed_fingerprint` are the batch's.
    Raises `ChoiceError` for a setup that is not in the batch or didn't clear the bar, and when no
    bar is set."""
    if cost_tolerance < 0:
        raise ChoiceError(f"The cost tolerance must be at least 0, got {cost_tolerance:g}.")
    result = next((r for r in results if r.setup.id == setup_id), None)
    if result is None:
        known = ", ".join(r.setup.id for r in results)
        raise ChoiceError(f"Setup {setup_id} is not in batch {batch_id}. Its setups: {known}.")
    if bar is None:
        raise ChoiceError("There is no bar to clear: no bar is set, so no setup can be chosen.")
    scores = result.scores
    if result.status is not SetupStatus.CLEARED or scores is None:
        raise ChoiceError(f"Setup {setup_id} didn't clear the bar: {_why(result, bar)}.")
    if scores.cost_per_completed is None:
        raise ChoiceError(
            f"Setup {setup_id} has no known cost per completed mission, so the gate couldn't "
            "check its cost. Choose a priced setup."
        )
    setup = result.setup
    return ChosenSetup(
        setup=ChosenSetupSpec(
            runner=setup.runner,
            effort=setup.effort,
            max_steps=setup.max_steps,
            prompt_id=WORKFLOW_PROMPT_ID if setup.runner == "workflow" else prompt_id,
            model=model,
        ),
        scores=ChosenScores(
            runs=scores.runs,
            passed=scores.passed,
            pass_rate=scores.pass_rate,
            interval_low=scores.interval.low,
            interval_high=scores.interval.high,
            cost_per_completed=scores.cost_per_completed,
            median_calls=scores.median_calls,
            median_latency_seconds=scores.median_latency_seconds,
            p95_latency_seconds=scores.p95_latency_seconds,
        ),
        eval_set=eval_set,
        feed_fingerprint=feed_fingerprint,
        bar_id=bar.id,
        batch_id=batch_id,
        cost_tolerance=cost_tolerance,
        chosen_on=today or date.today(),
    )


def _why(result: SetupResult, bar: QualityBar) -> str:
    """Why a setup didn't clear the bar, such as `eliminated after 2 of 18 runs`."""
    runs = f"{result.runs} of {result.cells} runs"
    if result.status is SetupStatus.BELOW and result.scores is not None:
        return f"pass rate {result.scores.pass_rate:.2f}, below {bar.min_pass_rate:g}"
    if result.status in (SetupStatus.ELIMINATED, SetupStatus.UNFINISHED):
        return f"{result.status} after {runs}"
    return str(result.status)


def write_chosen(path: Path, chosen: ChosenSetup) -> None:
    """Write the chosen setup file, making its folder when there is none."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(chosen.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_chosen(path: Path) -> ChosenSetup | None:
    """The chosen setup in `path`, or None when no setup has been chosen yet."""
    if not path.exists():
        return None
    return ChosenSetup.model_validate_json(path.read_text(encoding="utf-8"))

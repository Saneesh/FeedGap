"""What `feedgap swarm` prints: the dry run's plan and estimate, and the batch summary."""

from collections import Counter
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from feedgap.gateway.settings import GatewaySettings
from feedgap.pricing.cost import decimal_text
from feedgap.runs.store import BatchStatus
from feedgap.runs.summary import cache_share_text, summarise
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.swarm.plan import Estimate, FeedMissions, Plan, categories_text


def skipped_line(feed_missions: FeedMissions) -> str | None:
    """Which missions the feed made the plan skip, and why; None when none were."""
    if not feed_missions.skipped:
        return None
    count = _count(len(feed_missions.skipped), "mission")
    categories = categories_text(feed_missions.missing_categories)
    return f"Skipped:     {count}: the feed has no {categories} products"


def dry_run_lines(
    plan: Plan,
    estimate: Estimate,
    settings: GatewaySettings,
    max_steps: int,
    skipped: str | None = None,
) -> list[str]:
    """The plan, the most calls it could make, its estimated cost, the caps and the rate limits.

    `skipped`, from `skipped_line`, follows the missions.
    """
    cells = len(plan.cells())
    lines = [
        "Swarm plan (dry run)",
        f"Cells:       {cells} ({_shape(plan)})",
        f"Personas:    {', '.join(persona or 'none' for persona in plan.personas)}",
        f"Missions:    {', '.join(plan.missions)}",
        *([skipped] if skipped else []),
        f"Runners:     {', '.join(plan.runners)}",
        f"Model:       {plan.model}",
        f"Prompt:      {plan.prompt_id}",
        f"Most calls:  {cells * max_steps} ({cells} cells × at most {max_steps} steps)",
        f"Estimate:    {_estimate_text(estimate, settings.run_budget)}",
        f"Run cap:     {_dollars(settings.run_budget)}",
        f"Batch cap:   {_dollars(settings.batch_budget)}",
        f"Rate limits: {settings.rate_rpm} requests and {settings.rate_tpm} tokens a minute",
        "Nothing was run or saved.",
    ]
    return lines


def _shape(plan: Plan) -> str:
    """How the cell count comes about, such as `3 personas × 6 missions × 1 repeat × 1 runner`."""
    return " × ".join(
        (
            _count(len(plan.personas), "persona"),
            _count(len(plan.missions), "mission"),
            _count(plan.repeats, "repeat"),
            _count(len(plan.runners), "runner"),
        )
    )


def _estimate_text(estimate: Estimate, run_cap: Decimal) -> str:
    if estimate.total is None:
        return "cost unknown, uncapped (the model has no price)"
    if estimate.from_stored_runs == 0:
        return f"at most {_dollars(estimate.total)}: the {_dollars(run_cap)} run cap for each cell"
    runs = _count(estimate.from_stored_runs, "stored run")
    # A mean has as many digits as the division gives; a hundredth of a cent is precise enough.
    rounded = estimate.total.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return f"{_dollars(rounded)}: the mean cost of {runs} on this model, per cell"


def _dollars(value: Decimal) -> str:
    """A dollar amount with at least two decimals: $0.50, $0.0216."""
    text = decimal_text(value)
    whole, _, cents = text.partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def batch_summary_lines(
    batch_id: str, status: BatchStatus, cells: int, runs: Sequence[RunRecord], cost: Decimal
) -> list[str]:
    """The batch as it stands: status, cells, every run saved so far, their outcomes, cost and the
    share of input the provider read from its prompt cache."""
    # `summarise` gives None for no runs; then no input tokens are known either.
    summary = summarise(runs)
    cache = cache_share_text(summary.input_tokens, summary.cache_read_tokens) if summary else "none"
    return [
        "",
        f"Batch:    {batch_id}",
        f"Status:   {status.value}",
        f"Cells:    {cells}",
        f"Runs:     {len(runs)} saved",
        f"Outcomes: {outcomes_text(runs)}",
        f"Cost:     {_dollars(cost)}",
        f"Cache:    {cache}",
    ]


def outcomes_text(runs: Sequence[RunRecord]) -> str:
    """How many runs ended each way, in the order outcomes are listed: `picked 3, no_pick 1`."""
    # `Counter` counts how often each value occurs.
    counts = Counter(run.outcome for run in runs)
    parts = [f"{outcome.value} {counts[outcome]}" for outcome in Outcome if counts[outcome]]
    return ", ".join(parts) or "none"

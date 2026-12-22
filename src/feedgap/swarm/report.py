"""What `feedgap swarm` prints: the dry run's plan and estimate."""

from decimal import Decimal

from feedgap.gateway.settings import GatewaySettings
from feedgap.pricing.cost import decimal_text
from feedgap.swarm.plan import Estimate, Plan


def dry_run_lines(
    plan: Plan, estimate: Estimate, settings: GatewaySettings, max_steps: int
) -> list[str]:
    """The plan, the most calls it could make, its estimated cost, the caps and the rate limits."""
    cells = len(plan.cells())
    return [
        "Swarm plan (dry run)",
        f"Cells:       {cells} ({_shape(plan)})",
        f"Personas:    {', '.join(persona or 'none' for persona in plan.personas)}",
        f"Missions:    {', '.join(plan.missions)}",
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
    return f"{_dollars(estimate.total)}: the mean cost of {runs} on this model, per cell"


def _dollars(value: Decimal) -> str:
    """A dollar amount with at least two decimals: $0.50, $0.0216."""
    text = decimal_text(value)
    whole, _, cents = text.partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"

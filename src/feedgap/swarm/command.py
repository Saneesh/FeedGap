"""`feedgap swarm`: many shopper runs at once, as one batch within a budget.

Every check happens before the first model client is built, as in `feedgap shop`: a bad option,
feed or setting never costs a model call.
"""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import load_settings
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import persona_ids
from feedgap.pricing.cost import total_cost
from feedgap.pricing.prices import ModelPrice, load_shipped_prices
from feedgap.prompts.loader import PromptError, load_prompt
from feedgap.runs.store import DEFAULT_STORE_PATH, RunFilter, RunStore, RunStoreError
from feedgap.shop.agent import DEFAULT_MAX_STEPS, SHOPPER_PROMPT_ID
from feedgap.shop.missions import MissionError, load_missions
from feedgap.shop.view import FeedView
from feedgap.swarm.plan import (
    Plan,
    PlanError,
    choose_missions,
    choose_personas,
    choose_runners,
    dry_run_estimate,
)
from feedgap.swarm.report import dry_run_lines
from feedgap.synth.write import DEFAULT_OUT

swarm_app = typer.Typer(help="Run many shoppers at once, as one batch within a budget.")


@dataclass(frozen=True)
class _Setup:
    """Everything a batch needs that can be checked before any model call."""

    plan: Plan
    gateway_settings: GatewaySettings
    price: ModelPrice | None


@swarm_app.callback(invoke_without_command=True)
def swarm(
    ctx: typer.Context,
    feed: Annotated[Path, typer.Option(help="JSON Lines feed the shoppers search.")] = (
        DEFAULT_OUT / "feed.jsonl"
    ),
    personas: Annotated[
        str | None,
        typer.Option(help="Comma-separated persona IDs (default: every persona folder)."),
    ] = None,
    missions: Annotated[
        str, typer.Option(help="core, all, or comma-separated mission IDs.")
    ] = "core",
    repeats: Annotated[int, typer.Option(min=1, help="Runs of each persona and mission.")] = 1,
    runner: Annotated[str, typer.Option(help="agent, workflow or both.")] = "agent",
    max_steps: Annotated[int, typer.Option(min=1, help="Most model calls a run may make.")] = (
        DEFAULT_MAX_STEPS
    ),
    prompt_id: Annotated[
        str, typer.Option("--prompt", help="The shopper prompt version, such as shopper/v2.")
    ] = SHOPPER_PROMPT_ID,
    store: Annotated[Path, typer.Option("--store", help="The run store file.")] = (
        DEFAULT_STORE_PATH
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print the plan and its cost; run nothing.")
    ] = False,
) -> None:
    """Run every persona on every mission, in parallel, within the run and batch caps."""
    if ctx.invoked_subcommand is not None:
        return
    setup = _prepare(feed, personas, missions, repeats, runner, prompt_id)
    if dry_run:
        stored = _stored_costs(store, setup.plan.model)
        run_cap = setup.gateway_settings.run_budget if setup.price else None
        estimate = dry_run_estimate(len(setup.plan.cells()), stored_costs=stored, run_cap=run_cap)
        typer.echo(
            "\n".join(dry_run_lines(setup.plan, estimate, setup.gateway_settings, max_steps))
        )
        return
    if "workflow" in setup.plan.runners:
        _fail("The workflow runner is not available yet. Use --runner agent.")
    _fail("Only --dry-run is available yet.")


def _prepare(
    feed: Path, personas: str | None, missions: str, repeats: int, runner: str, prompt_id: str
) -> _Setup:
    """Check every option, the feed and the settings, and build the plan. Fails naming a problem."""
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    try:
        packs = load_packs()
        known_missions = load_missions(packs=packs)
        view = FeedView.of(import_feed(feed), packs)
        settings = load_settings()
        gateway_settings = load_gateway_settings()
        prompt = load_prompt(prompt_id)
        plan = Plan(
            personas=choose_personas(personas, persona_ids()),
            missions=choose_missions(missions, known_missions),
            repeats=repeats,
            runners=choose_runners(runner),
            prompt_id=prompt.id,
            model=_model_text(settings.models[Role.PERSONA]),
            feed_fingerprint=view.fingerprint,
        )
    except (FeedError, PromptError, MissionError, PlanError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    model_ref = settings.models[Role.PERSONA]
    price = load_shipped_prices().price_for(model_ref.provider, model_ref.model_id)
    return _Setup(plan=plan, gateway_settings=gateway_settings, price=price)


def _model_text(model: ModelRef) -> str:
    """A model as `provider:model ID`, as settings and the price file name it."""
    return f"{model.provider}:{model.model_id}"


def _stored_costs(store: Path, model: str) -> list[Decimal]:
    """The cost of each stored run on `model` (`provider:model ID`) whose cost is known."""
    # A store that doesn't exist yet has no runs; a dry run mustn't create it.
    if not store.exists():
        return []
    provider, _, model_id = model.partition(":")
    try:
        records = RunStore.open(store).select(RunFilter(provider=provider, model=model_id))
    except RunStoreError as error:
        _fail(str(error))
    costs = (total_cost(step.cost for step in record.steps) for record in records)
    return [cost for cost in costs if cost is not None]


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

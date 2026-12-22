"""`feedgap swarm`: many shopper runs at once, as one batch within a budget.

Every check happens before the first model client is built, as in `feedgap shop`: a bad option,
feed or setting never costs a model call.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.catalog.product import Product
from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings, load_settings
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.gateway.build import build_gateway
from feedgap.gateway.gateway import Gateway
from feedgap.gateway.retry import RateLimited
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.models.clients import chat_model_for
from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.personas.loader import PersonaError, load_persona, persona_ids
from feedgap.pricing.cost import total_cost
from feedgap.pricing.prices import ModelPrice, PriceFile, load_shipped_prices
from feedgap.prompts.loader import Prompt, PromptError, load_prompt
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.local_models import load_embedder, load_reranker
from feedgap.retrieval.rerank import Reranker
from feedgap.retrieval.settings import load_retrieval_settings
from feedgap.runs.store import (
    DEFAULT_STORE_PATH,
    BatchRecord,
    BatchStatus,
    RunFilter,
    RunStore,
    RunStoreError,
)
from feedgap.shop.agent import DEFAULT_MAX_STEPS, SHOPPER_PROMPT_ID, RunRecord, run_shopper, utc_now
from feedgap.shop.missions import Mission, MissionError, load_missions
from feedgap.shop.view import FeedView
from feedgap.swarm.plan import (
    Cell,
    Plan,
    PlanError,
    choose_missions,
    choose_personas,
    choose_runners,
    dry_run_estimate,
)
from feedgap.swarm.report import dry_run_lines
from feedgap.swarm.runner import BatchResult, RunCell, run_batch
from feedgap.synth.write import DEFAULT_OUT
from feedgap.telemetry.logs import LOG_FILE_NAME, log_to_file
from feedgap.telemetry.settings import TelemetrySettings, load_telemetry_settings
from feedgap.telemetry.spans import SpanTelemetry
from feedgap.telemetry.tracing import setup_tracing

swarm_app = typer.Typer(help="Run many shoppers at once, as one batch within a budget.")


@dataclass(frozen=True)
class _Setup:
    """Everything a batch needs that can be checked before any model call."""

    plan: Plan
    products: tuple[Product, ...]
    packs: Mapping[str, CategoryPack]
    missions: Mapping[str, Mission]
    prompt: Prompt
    # The plan's personas, loaded; a cell with no persona has none.
    personas: Mapping[str, Prompt]
    settings: Settings
    model_ref: ModelRef
    gateway_settings: GatewaySettings
    telemetry_settings: TelemetrySettings
    prices: PriceFile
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
    workers: Annotated[int, typer.Option(min=1, help="Runs at the same time.")] = 4,
    allow_unpriced: Annotated[
        bool,
        typer.Option("--allow-unpriced", help="Run a model with no price, with no cost cap."),
    ] = False,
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
    if setup.price is None and not allow_unpriced:
        _fail(
            f"The model {setup.plan.model} has no price, so its cost can't be known or capped. "
            "Give --allow-unpriced to run the batch uncapped."
        )
    batch = BatchRecord(
        batch_id=str(uuid.uuid4()),
        started_at=utc_now(),
        plan=setup.plan.to_mapping(),
        run_budget=setup.gateway_settings.run_budget if setup.price else None,
        batch_budget=setup.gateway_settings.batch_budget if setup.price else None,
        status=BatchStatus.RUNNING,
        cost=Decimal(0),
    )
    run_store = _open_store(store)
    run_store.save_batch(batch)
    cells = setup.plan.cells()
    typer.echo(f"Batch {batch.batch_id}: {len(cells)} cells on {workers} workers")
    typer.echo(f"Caps:  {_caps_text(batch)}")
    result = _run(setup, batch, cells, run_store, workers=workers, max_steps=max_steps)
    typer.echo(f"Batch {batch.batch_id}: {result.status.value}, {len(result.runs)} runs saved")
    typer.echo("\n".join(_stop_lines(batch.batch_id, result)))


def _run(
    setup: _Setup,
    batch: BatchRecord,
    cells: tuple[Cell, ...],
    store: RunStore,
    *,
    workers: int,
    max_steps: int,
) -> BatchResult:
    """Run `cells` of `batch`, with logs and traces, sharing one gateway."""
    # A local model loads (and, the first time, downloads) here, before any chat model call. It is
    # read-only once loaded, so every run can share it.
    retrieval_settings = load_retrieval_settings()
    embedder = load_embedder(retrieval_settings)
    reranker = load_reranker(retrieval_settings)
    gateway = build_gateway(setup.gateway_settings)
    tracing = setup_tracing(setup.telemetry_settings)
    run_cell = _cell_runner(
        setup, batch.batch_id, gateway, tracing.telemetry, embedder, reranker, max_steps
    )
    try:
        with log_to_file(store.path.parent / LOG_FILE_NAME, setup.telemetry_settings.log_level):
            return run_batch(
                cells,
                run_cell,
                batch=batch,
                store=store,
                workers=workers,
                progress=typer.echo,
                run_cap=batch.run_budget,
                batch_cap=batch.batch_budget,
            )
    finally:
        # Send the spans still queued, waiting at most a few seconds, even if the batch raised.
        tracing.close()


def _cell_runner(
    setup: _Setup,
    batch_id: str,
    gateway: Gateway,
    telemetry: SpanTelemetry,
    embedder: Embedder | None,
    reranker: Reranker | None,
    max_steps: int,
) -> RunCell:
    """The function that runs one cell, on a worker thread."""

    def run_cell(cell: Cell) -> RunRecord:
        # Each run builds its own client and its own view of the feed: the view's search index
        # belongs to this run's thread alone.
        model = chat_model_for(Role.PERSONA, setup.settings)
        return run_shopper(
            model,
            setup.model_ref,
            setup.prompt,
            setup.missions[cell.mission_id],
            FeedView.of(setup.products, setup.packs),
            max_steps=max_steps,
            prices=setup.prices,
            telemetry=telemetry,
            embedder=embedder,
            reranker=reranker,
            persona=setup.personas[cell.persona_id] if cell.persona_id else None,
            gateway=gateway,
            batch_id=batch_id,
            repeat=cell.repeat,
            # A daily limit stops the batch instead of ending this run `error`.
            raise_on=(RateLimited,),
        )

    return run_cell


def _prepare(
    feed: Path, personas: str | None, missions: str, repeats: int, runner: str, prompt_id: str
) -> _Setup:
    """Check every option, the feed and the settings, and build the plan. Fails naming a problem."""
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    try:
        packs = load_packs()
        known_missions = load_missions(packs=packs)
        products = import_feed(feed)
        # Refuses a feed with several merchants, before any model call.
        view = FeedView.of(products, packs)
        settings = load_settings()
        gateway_settings = load_gateway_settings()
        telemetry_settings = load_telemetry_settings()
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
        personas_loaded = {p: load_persona(p) for p in plan.personas if p is not None}
    except (FeedError, PromptError, MissionError, PlanError, PersonaError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    model_ref = settings.models[Role.PERSONA]
    prices = load_shipped_prices()
    return _Setup(
        plan=plan,
        products=products,
        packs=packs,
        missions=known_missions,
        prompt=prompt,
        personas=personas_loaded,
        settings=settings,
        model_ref=model_ref,
        gateway_settings=gateway_settings,
        telemetry_settings=telemetry_settings,
        prices=prices,
        price=prices.price_for(model_ref.provider, model_ref.model_id),
    )


def _stop_lines(batch_id: str, result: BatchResult) -> list[str]:
    """Why the batch stopped early and how to finish it; nothing for a finished batch."""
    resume = f"Finish it later with: feedgap swarm resume {batch_id}"
    if result.status is BatchStatus.RATE_LIMITED:
        wait = result.retry_after_seconds or 0
        return [f"The provider asks to wait {wait:g} seconds (a daily limit?).", resume]
    if result.status is BatchStatus.STOPPED:
        return ["Stopped: the running cells finished and were saved.", resume]
    if result.status is BatchStatus.BUDGET:
        return [
            "The batch cap was reached. Raise FEEDGAP_BATCH_BUDGET to run the rest.",
            resume,
        ]
    return []


def _caps_text(batch: BatchRecord) -> str:
    if batch.run_budget is None or batch.batch_budget is None:
        return "cost unknown, uncapped"
    return f"${batch.run_budget} per run, ${batch.batch_budget} per batch"


def _model_text(model: ModelRef) -> str:
    """A model as `provider:model ID`, as settings and the price file name it."""
    return f"{model.provider}:{model.model_id}"


def _stored_costs(store: Path, model: str) -> list[Decimal]:
    """The cost of each stored run on `model` (`provider:model ID`) whose cost is known."""
    # A store that doesn't exist yet has no runs; a dry run mustn't create it.
    if not store.exists():
        return []
    provider, _, model_id = model.partition(":")
    records = _open_store(store).select(RunFilter(provider=provider, model=model_id))
    costs = (total_cost(step.cost for step in record.steps) for record in records)
    return [cost for cost in costs if cost is not None]


def _open_store(path: Path) -> RunStore:
    try:
        return RunStore.open(path)
    except RunStoreError as error:
        _fail(str(error))


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

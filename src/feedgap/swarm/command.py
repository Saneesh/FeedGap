"""`feedgap swarm`: many shopper runs at once, as one batch within a budget.

Every check happens before the first model client is built, as in `feedgap shop`: a bad option,
feed or setting never costs a model call.
"""

import uuid
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.catalog.product import Product
from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings, load_settings
from feedgap.evals.bar import BarError, bar_path, bar_text, load_bar
from feedgap.evals.scores import run_cost
from feedgap.evals.setups import Setup
from feedgap.evals.sweep import (
    Elimination,
    cheapest_first,
    elimination_lines,
    measured_costs,
    order_cells,
    run_passes,
    setup_of,
)
from feedgap.feed.identity import feed_fingerprint
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.gateway.build import build_gateway
from feedgap.gateway.gateway import Gateway
from feedgap.gateway.retry import RateLimited
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.losses.report import (
    AnswerKeyMissing,
    judge_runs,
    loss_summary_lines,
    read_truth,
)
from feedgap.models.clients import chat_model_for, check_reasoning_effort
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
from feedgap.shop.agent import (
    DEFAULT_MAX_STEPS,
    SHOPPER_PROMPT_ID,
    Outcome,
    RunRecord,
    run_shopper,
    utc_now,
)
from feedgap.shop.missions import Mission, MissionError, load_missions
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import WORKFLOW_PROMPT_ID, run_workflow, workflow_sections
from feedgap.swarm.plan import (
    Cell,
    Plan,
    PlanError,
    choose_missions,
    choose_personas,
    choose_runners,
    dry_run_estimate,
    follow_feed,
    mean_calls,
    request_estimate,
)
from feedgap.swarm.report import batch_summary_lines, dry_run_lines, skipped_line
from feedgap.swarm.runner import BatchResult, RunCell, run_batch
from feedgap.synth.write import DEFAULT_OUT
from feedgap.telemetry.logs import LOG_FILE_NAME, log_to_file
from feedgap.telemetry.settings import TelemetrySettings, load_telemetry_settings
from feedgap.telemetry.spans import SpanTelemetry
from feedgap.telemetry.tracing import setup_tracing

swarm_app = typer.Typer(help="Run many shoppers at once, as one batch within a budget.")


@dataclass(frozen=True)
class BatchSetup:
    """Everything a batch needs that can be checked before any model call."""

    plan: Plan
    # The feed the shoppers search, named in the resume hint of a sweep.
    feed: Path
    # The `Skipped:` line, when the feed made the plan skip missions.
    skipped: str | None
    products: tuple[Product, ...]
    packs: Mapping[str, CategoryPack]
    missions: Mapping[str, Mission]
    # Read only after the batch, to judge its runs: a batch can run on a feed with no key.
    answer_key: Path
    # The agent's prompt, and the workflow's when the plan runs the workflow.
    prompt: Prompt
    workflow_prompt: Prompt | None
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
    answer_key: Annotated[
        Path, typer.Option(help="Answer key the batch summary judges the runs against.")
    ] = DEFAULT_OUT / "answer_key.json",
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
        str,
        typer.Option(
            "--prompt",
            help="The agent's prompt version, such as shopper/v2. Workflow cells run workflow/v1.",
        ),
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

    def plan_from(
        known: Mapping[str, Mission],
        model: str,
        feed_fingerprint: str,
        categories: Set[str],
        effort: str | None,
    ) -> tuple[Plan, str | None]:
        chosen = follow_feed(
            choose_missions(missions, known),
            known,
            categories,
            named=missions not in ("core", "all"),
        )
        plan = Plan(
            personas=choose_personas(personas, persona_ids()),
            missions=chosen.kept,
            repeats=repeats,
            runners=choose_runners(runner),
            prompt_id=prompt_id,
            model=model,
            feed_fingerprint=feed_fingerprint,
            efforts=(effort,),
            max_steps=(max_steps,),
        )
        return plan, skipped_line(chosen)

    setup = prepare_batch(feed, answer_key, prompt_id, plan_from)
    start_batch(
        setup,
        store=store,
        workers=workers,
        allow_unpriced=allow_unpriced,
        dry_run=dry_run,
        max_steps=max_steps,
    )


def start_batch(
    setup: BatchSetup,
    *,
    store: Path,
    workers: int,
    allow_unpriced: bool,
    dry_run: bool,
    max_steps: int,
) -> None:
    """Print the dry run, or save a new batch for the plan and run it. `feedgap swarm` and
    `feedgap evals sweep` both start their batches here. `max_steps` is the agent's step limit the
    dry run's most calls show for a plan with one."""
    if dry_run:
        stored = _stored_costs(store, setup.plan.model)
        run_cap = setup.gateway_settings.run_budget if setup.price else None
        estimate = dry_run_estimate(len(setup.plan.cells()), stored_costs=stored, run_cap=run_cap)
        requests = request_estimate(
            setup.plan.cells(), mean_calls(_stored_calls(store, setup.plan.model))
        )
        lines = dry_run_lines(
            setup.plan,
            estimate,
            setup.gateway_settings,
            max_steps,
            setup.skipped,
            requests=requests,
            sweep=_sweep_lines(setup, store) if setup.plan.eliminates else (),
        )
        typer.echo("\n".join(lines))
        return
    _check_runnable(setup, allow_unpriced=allow_unpriced)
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
    gate = _gate_for(setup, saved=(), eliminate=True)
    _run_and_report(
        setup, batch, _ordered(setup, setup.plan.cells(), store), run_store, workers, gate
    )


def _ordered(setup: BatchSetup, cells: tuple[Cell, ...], store: Path) -> tuple[Cell, ...]:
    """A sweep's cells, setup by setup cheapest-estimated first; other batches' as planned."""
    if not setup.plan.eliminates:
        return cells
    return order_cells(cells, _setups_in_order(setup, store))


def _setups_in_order(setup: BatchSetup, store: Path) -> tuple[Setup, ...]:
    """The plan's setups, cheapest-estimated first from the store's runs on the model."""
    setups = tuple(dict.fromkeys(setup_of(cell) for cell in setup.plan.cells()))
    samples = [
        (record.runner, record.max_steps, run_cost(record, setup.price))
        for record in _stored_records(store, setup.plan.model)
    ]
    return cheapest_first(setups, measured_costs(samples), setup.price)


def _sweep_lines(setup: BatchSetup, store: Path) -> list[str]:
    """A sweep's dry-run lines: its setups in the order they run, and the quality bar."""
    setups = _setups_in_order(setup, store)
    try:
        bar = load_bar(bar_path())
    except BarError as error:
        _fail(str(error))
    eliminate = "" if bar is None else ", setups that can't clear it are eliminated"
    return [
        f"Setups:      {len(setups)}, cheapest first: {', '.join(s.id for s in setups)}",
        f"Bar:         {bar_text(bar)}{eliminate}",
    ]


@swarm_app.command("resume")
def resume(
    batch_id: Annotated[str, typer.Argument(help="The batch's ID, as `feedgap swarm` printed it.")],
    feed: Annotated[Path, typer.Option(help="JSON Lines feed the shoppers search.")] = (
        DEFAULT_OUT / "feed.jsonl"
    ),
    answer_key: Annotated[
        Path, typer.Option(help="Answer key the batch summary judges the runs against.")
    ] = DEFAULT_OUT / "answer_key.json",
    store: Annotated[Path, typer.Option("--store", help="The run store file.")] = (
        DEFAULT_STORE_PATH
    ),
    workers: Annotated[int, typer.Option(min=1, help="Runs at the same time.")] = 4,
    allow_unpriced: Annotated[
        bool,
        typer.Option("--allow-unpriced", help="Run a model with no price, with no cost cap."),
    ] = False,
    eliminate: Annotated[
        bool,
        typer.Option(
            "--eliminate/--no-eliminate",
            help="In a sweep, skip the cells of setups that can no longer clear the bar.",
        ),
    ] = True,
) -> None:
    """Run the cells of a stopped batch that have no saved run, with the batch's own plan.

    The plan holds each cell's effort and step limit; a stage 5 batch's plan, which has neither,
    runs with no effort and 8 steps, as its runs did.

    The current caps apply; the batch's cost so far counts against the batch cap. In a sweep,
    elimination is worked out again from the saved runs, so an eliminated setup's cells stay
    skipped unless `--no-eliminate` is given.
    """
    if not store.exists():
        _fail(f"There is no batch {batch_id!r}: there is no run store at {store}.")
    run_store = _open_store(store)
    try:
        batch = run_store.load_batch(batch_id)
    except RunStoreError as error:
        _fail(str(error))
    stored_plan = Plan.from_mapping(batch.plan)

    def same_plan(
        known: Mapping[str, Mission],
        model: str,
        feed_fingerprint: str,
        categories: Set[str],
        effort: str | None,
    ) -> tuple[Plan, str | None]:
        """The batch's plan, refused if today's model or feed isn't the one it was run with."""
        if model != stored_plan.model:
            raise PlanError(
                f"Batch {batch_id} was run with the model {stored_plan.model}, but the persona "
                f"model is now {model}. Set FEEDGAP_DEFAULT_MODEL back to resume it."
            )
        if feed_fingerprint != stored_plan.feed_fingerprint:
            raise PlanError(
                f"Batch {batch_id} was run on the feed {stored_plan.feed_fingerprint[:12]}, but "
                f"{feed} is the feed {feed_fingerprint[:12]}. Give the batch's feed with --feed."
            )
        return stored_plan, None

    setup = prepare_batch(feed, answer_key, stored_plan.prompt_id, same_plan)
    saved = [(_cell_of(run), run) for run in run_store.batch_runs(batch_id)]
    done = {cell for cell, _ in saved}
    missing = tuple(cell for cell in stored_plan.cells() if cell not in done)
    if not missing:
        typer.echo(f"Batch {batch_id} is complete: all {len(done)} cells have a run.")
        return
    _check_runnable(setup, allow_unpriced=allow_unpriced)
    gate = _gate_for(setup, saved=saved, eliminate=eliminate)
    # The current caps apply, so a batch stopped at its cap can be finished by raising it.
    resumed = replace(
        batch,
        run_budget=setup.gateway_settings.run_budget if setup.price else None,
        batch_budget=setup.gateway_settings.batch_budget if setup.price else None,
    )
    run_store.update_batch(batch_id, BatchStatus.RUNNING, batch.cost)
    typer.echo(
        f"Resuming batch {batch_id}: {len(missing)} of {len(stored_plan.cells())} cells left"
    )
    _run_and_report(setup, resumed, _ordered(setup, missing, store), run_store, workers, gate)


def _gate_for(
    setup: BatchSetup, *, saved: Sequence[tuple[Cell, RunRecord]], eliminate: bool
) -> Elimination | None:
    """The sweep's elimination, with `saved` runs counted; None when the batch isn't a sweep,
    elimination is turned off, or there is no quality bar file."""
    if not setup.plan.eliminates or not eliminate:
        return None
    try:
        bar = load_bar(bar_path())
    except BarError as error:
        _fail(str(error))
    if bar is None:
        return None
    try:
        truth = read_truth(setup.products, setup.answer_key, setup.packs)
    except AnswerKeyMissing as error:
        _fail(f"Elimination judges each run against the answer key: {error}")
    passed = run_passes(setup.missions, truth)
    return Elimination.of(setup.plan.cells(), bar.min_pass_rate, passed, saved)


def _cell_of(record: RunRecord) -> Cell:
    """The cell a saved run belongs to. A run saved before stage 6 recorded no step limit: it ran
    with the default, 8 (a workflow cell takes its fixed steps anyway)."""
    return Cell(
        record.persona_id,
        record.mission_id,
        record.repeat or 1,
        record.runner,
        record.reasoning_effort,
        record.max_steps or DEFAULT_MAX_STEPS,
    )


def _check_runnable(setup: BatchSetup, *, allow_unpriced: bool) -> None:
    """Fail before any model call for a plan that can't run yet, or can't be capped."""
    if setup.price is None and not allow_unpriced:
        _fail(
            f"The model {setup.plan.model} has no price, so its cost can't be known or capped. "
            "Give --allow-unpriced to run the batch uncapped."
        )


def _run_and_report(
    setup: BatchSetup,
    batch: BatchRecord,
    cells: tuple[Cell, ...],
    store: RunStore,
    workers: int,
    gate: Elimination | None = None,
) -> None:
    typer.echo(f"Batch {batch.batch_id}: {len(cells)} cells on {workers} workers")
    typer.echo(f"Caps:  {_caps_text(batch)}")
    if setup.skipped:
        typer.echo(setup.skipped)
    result = _run(setup, batch, cells, store, workers=workers, gate=gate)
    # The whole batch, with the runs of any earlier call that this one resumed.
    runs = store.batch_runs(batch.batch_id)
    summary = batch_summary_lines(
        batch.batch_id, result.status, len(setup.plan.cells()), runs, result.cost
    )
    if gate is not None:
        # Worked out again from every saved run, so the lines cover earlier calls too.
        final = Elimination.of(
            setup.plan.cells(), gate.min_pass_rate, gate.passed, [(_cell_of(r), r) for r in runs]
        )
        summary += elimination_lines(final)
    typer.echo("\n".join(summary + _loss_lines(setup, runs) + _stop_lines(setup, batch, result)))
    # A batch stopped at its cap or by a rate limit did what it could; a run that ended `error`
    # is a failed command. Ctrl-C gives 130, the usual code for an interrupted command.
    if result.status is BatchStatus.STOPPED:
        raise typer.Exit(code=130)
    if any(run.outcome is Outcome.ERROR for run in runs):
        raise typer.Exit(code=1)


def _run(
    setup: BatchSetup,
    batch: BatchRecord,
    cells: tuple[Cell, ...],
    store: RunStore,
    *,
    workers: int,
    gate: Elimination | None = None,
) -> BatchResult:
    """Run `cells` of `batch`, with logs and traces, sharing one gateway."""
    # A local model loads (and, the first time, downloads) here, before any chat model call. It is
    # read-only once loaded, so every run can share it.
    retrieval_settings = load_retrieval_settings()
    embedder = load_embedder(retrieval_settings)
    reranker = load_reranker(retrieval_settings)
    gateway = build_gateway(setup.gateway_settings)
    tracing = setup_tracing(setup.telemetry_settings)
    run_cell = _cell_runner(setup, batch.batch_id, gateway, tracing.telemetry, embedder, reranker)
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
                gate=gate,
            )
    finally:
        # Send the spans still queued, waiting at most a few seconds, even if the batch raised.
        tracing.close()


def _cell_runner(
    setup: BatchSetup,
    batch_id: str,
    gateway: Gateway,
    telemetry: SpanTelemetry,
    embedder: Embedder | None,
    reranker: Reranker | None,
) -> RunCell:
    """The function that runs one cell, on a worker thread."""

    def run_cell(cell: Cell) -> RunRecord:
        # Each run builds its own client and its own view of the feed: the view's search index
        # belongs to this run's thread alone.
        # The cell's own effort, since a sweep's cells differ in it; `prepare_batch` checked the
        # model takes it.
        model = chat_model_for(Role.PERSONA, replace(setup.settings, reasoning_effort=cell.effort))
        mission = setup.missions[cell.mission_id]
        view = FeedView.of(setup.products, setup.packs)
        persona = setup.personas[cell.persona_id] if cell.persona_id else None
        if cell.runner == "workflow":
            # `prepare_batch` loads the workflow prompt whenever the plan has workflow cells.
            assert setup.workflow_prompt is not None
            return run_workflow(
                model,
                setup.model_ref,
                setup.workflow_prompt,
                mission,
                view,
                prices=setup.prices,
                telemetry=telemetry,
                embedder=embedder,
                reranker=reranker,
                persona=persona,
                gateway=gateway,
                batch_id=batch_id,
                repeat=cell.repeat,
                raise_on=(RateLimited,),
                reasoning_effort=cell.effort,
            )
        return run_shopper(
            model,
            setup.model_ref,
            setup.prompt,
            mission,
            view,
            max_steps=cell.max_steps,
            prices=setup.prices,
            telemetry=telemetry,
            embedder=embedder,
            reranker=reranker,
            persona=persona,
            gateway=gateway,
            batch_id=batch_id,
            repeat=cell.repeat,
            # A daily limit stops the batch instead of ending this run `error`.
            raise_on=(RateLimited,),
            # The effort the client was built with, so the cache key and record match it.
            reasoning_effort=cell.effort,
        )

    return run_cell


# Builds the plan from the missions, the persona model (`provider:model ID`), the feed's
# fingerprint and categories, and the configured reasoning effort (None: none). Returns it with the
# `Skipped:` line, if any; raises `PlanError` for a plan that can't be made.
PlanFrom = Callable[
    [Mapping[str, Mission], str, str, Set[str], str | None], tuple[Plan, str | None]
]


def prepare_batch(feed: Path, answer_key: Path, prompt_id: str, plan_from: PlanFrom) -> BatchSetup:
    """Check the feed, the settings and the prompt, and build the plan. Fails naming a problem."""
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
        plan, skipped = plan_from(
            known_missions,
            _model_text(settings.models[Role.PERSONA]),
            view.fingerprint,
            frozenset(product.category for product in products),
            settings.reasoning_effort,
        )
        # Every effort the plan sends must be one the model takes: refused here, before any call,
        # rather than by the provider on every call of the batch.
        for effort in plan.efforts:
            check_reasoning_effort(settings.models[Role.PERSONA], effort)
        personas_loaded = {p: load_persona(p) for p in plan.personas if p is not None}
        workflow_prompt = load_prompt(WORKFLOW_PROMPT_ID) if "workflow" in plan.runners else None
        if workflow_prompt is not None:
            # Refuses a prompt without the plan and decide sections, before any model call.
            workflow_sections(workflow_prompt)
    except (FeedError, PromptError, MissionError, PlanError, PersonaError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    model_ref = settings.models[Role.PERSONA]
    prices = load_shipped_prices()
    return BatchSetup(
        plan=plan,
        feed=feed,
        skipped=skipped,
        products=products,
        packs=packs,
        missions=known_missions,
        answer_key=answer_key,
        prompt=prompt,
        workflow_prompt=workflow_prompt,
        personas=personas_loaded,
        settings=settings,
        model_ref=model_ref,
        gateway_settings=gateway_settings,
        telemetry_settings=telemetry_settings,
        prices=prices,
        price=prices.price_for(model_ref.provider, model_ref.model_id),
    )


def _loss_lines(setup: BatchSetup, runs: Sequence[RunRecord]) -> list[str]:
    """The batch's verdicts and loss classes, or why its runs can't be judged."""
    try:
        truth = read_truth(setup.products, setup.answer_key, setup.packs)
    except AnswerKeyMissing as error:
        return [f"Losses:   not judged: {error}"]
    fingerprint = feed_fingerprint(setup.products)
    return loss_summary_lines(judge_runs(runs, setup.missions, truth, fingerprint))


def _stop_lines(setup: BatchSetup, batch: BatchRecord, result: BatchResult) -> list[str]:
    """Why the batch stopped early and how to finish it; nothing for a finished batch. A sweep
    runs on the clean feed, not the default one, so its hint names its feed and answer key."""
    resume = f"Finish it later with: feedgap swarm resume {batch.batch_id}"
    if setup.plan.eliminates:
        resume += f" --feed {setup.feed} --answer-key {setup.answer_key}"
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


def _stored_records(store: Path, model: str) -> tuple[RunRecord, ...]:
    """Every stored run on `model` (`provider:model ID`); none when there is no store yet."""
    if not store.exists():
        return ()
    provider, _, model_id = model.partition(":")
    return _open_store(store).select(RunFilter(provider=provider, model=model_id))


def _stored_costs(store: Path, model: str) -> list[Decimal]:
    """The cost of each stored run on `model` (`provider:model ID`) whose cost is known."""
    # A store that doesn't exist yet has no runs; a dry run mustn't create it.
    if not store.exists():
        return []
    provider, _, model_id = model.partition(":")
    records = _open_store(store).select(RunFilter(provider=provider, model=model_id))
    costs = (total_cost(step.cost for step in record.steps) for record in records)
    return [cost for cost in costs if cost is not None]


def _stored_calls(store: Path, model: str) -> list[tuple[str, int | None, int]]:
    """`(runner, max steps, calls)` of each stored run on `model` (`provider:model ID`)."""
    if not store.exists():
        return []
    provider, _, model_id = model.partition(":")
    records = _open_store(store).select(RunFilter(provider=provider, model=model_id))
    return [(record.runner, record.max_steps, len(record.steps)) for record in records]


def _open_store(path: Path) -> RunStore:
    try:
        return RunStore.open(path)
    except RunStoreError as error:
        _fail(str(error))


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

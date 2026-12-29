"""FeedGap's command line."""

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.config.errors import ConfigError
from feedgap.config.roles import Role
from feedgap.config.settings import (
    REASONING_EFFORTS,
    Settings,
    load_settings,
    parse_reasoning_effort,
)
from feedgap.evals.command import evals_app
from feedgap.feed.identity import feed_fingerprint
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.fix.command import fix
from feedgap.gateway.build import build_gateway
from feedgap.gateway.settings import load_gateway_settings
from feedgap.losses.report import (
    AnswerKeyMissing,
    LossGroup,
    judge_runs,
    losses_report,
    read_truth,
)
from feedgap.models.clients import VISION_SETTING, chat_model_for, load_capabilities
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import PersonaError, load_persona
from feedgap.pricing.prices import load_shipped_prices
from feedgap.pricing.report import prices_report
from feedgap.prompts.loader import PromptError, load_prompt
from feedgap.retrieval.evaluate import evaluate
from feedgap.retrieval.local_models import load_embedder, load_reranker
from feedgap.retrieval.report import retrieval_report
from feedgap.retrieval.settings import load_retrieval_settings
from feedgap.retrieval.truth import Truth
from feedgap.runs.report import GroupField, parse_since, runs_report
from feedgap.runs.store import (
    DEFAULT_EFFORT,
    DEFAULT_STORE_PATH,
    RunFilter,
    RunStore,
    RunStoreError,
)
from feedgap.scan.compare import compare, expected_findings, findings_of
from feedgap.scan.conflicts import check_feed_conflicts
from feedgap.scan.gaps import scan_feed_gaps
from feedgap.scan.report import comparison_report, findings_report
from feedgap.shop.agent import (
    DEFAULT_MAX_STEPS,
    SHOPPER_PROMPT_ID,
    Outcome,
    RunRecord,
    run_shopper,
    utc_now,
)
from feedgap.shop.missions import MissionError, load_missions
from feedgap.shop.report import (
    budget_description,
    run_cost_lines,
    run_header,
    run_report,
    run_version_lines,
    search_description,
)
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import (
    WORKFLOW_MAX_CALLS,
    WORKFLOW_PROMPT_ID,
    run_workflow,
    workflow_sections,
)
from feedgap.swarm.command import swarm_app
from feedgap.synth.answer_key import AnswerKeyError, read_answer_key
from feedgap.synth.write import (
    DEFAULT_CLEAN_OUT,
    DEFAULT_COUNT,
    DEFAULT_OUT,
    DEFAULT_SEED,
    write_catalog,
)
from feedgap.telemetry.logs import LOG_FILE_NAME, log_to_file
from feedgap.telemetry.settings import load_telemetry_settings
from feedgap.telemetry.tracing import setup_tracing

# The log file sits beside the run store, so one folder holds both.

app = typer.Typer(no_args_is_help=True, help="Find the product facts AI shoppers can't see.")
config_app = typer.Typer(no_args_is_help=True, help="Inspect FeedGap's configuration.")
app.add_typer(config_app, name="config")
data_app = typer.Typer(no_args_is_help=True, help="Generate FeedGap's synthetic catalog.")
app.add_typer(data_app, name="data")
runs_app = typer.Typer(help="Compare stored shopper runs, or show one. Calls no model.")
app.add_typer(runs_app, name="runs")
app.add_typer(swarm_app, name="swarm")
app.add_typer(evals_app, name="evals")
app.command("fix")(fix)

StoreOption = Annotated[Path, typer.Option("--store", help="The run store file.")]


@config_app.command("check")
def check() -> None:
    """Show which model each role uses and whether its provider has a key. Calls no provider."""
    problems: list[str] = []
    settings = gateway = None
    # Both groups of settings are checked, so every problem is listed at once.
    try:
        settings = load_settings()
    except ConfigError as error:
        problems.extend(error.problems)
    try:
        gateway = load_gateway_settings()
    except ConfigError as error:
        problems.extend(error.problems)
    if problems or settings is None or gateway is None:
        typer.echo("Configuration problems:", err=True)
        for problem in problems:
            typer.echo(f"  - {problem}", err=True)
        raise typer.Exit(code=1)
    for line in describe(settings):
        typer.echo(line)
    typer.echo(f"Reasoning effort: {settings.reasoning_effort or 'provider default'}")
    typer.echo(f"Daily requests:   {gateway.rate_rpd} requests a day, for estimates only")


def describe(settings: Settings) -> list[str]:
    """One line per role: its name, its model and whether its provider has a key.

    The `vision` line also says whether its model reads images (stage 8). One that doesn't is only
    a warning here: the shopper and the text fix pass need no vision model, and `fix --images`
    refuses to start on its own.
    """
    rows = [("default", settings.default_model)] + [
        (role.value, model) for role, model in settings.models.items()
    ]
    capabilities = load_capabilities()
    lines: list[str] = []
    for name, model in rows:
        line = (
            f"{name:<8} {f'{model.provider}:{model.model_id}':<40} "
            f"{'key present' if model.provider in settings.api_keys else 'key missing'}"
        )
        if name == Role.VISION.value:
            line += (
                ", reads images"
                if capabilities.reads_images(model)
                else f", reads no images: image fix runs refuse to start until {VISION_SETTING} "
                "names a model that does"
            )
        lines.append(line)
    return lines


@data_app.command("generate")
def generate(
    out: Annotated[
        Path | None,
        typer.Option(
            help=f"Folder to write the catalog to (default: {DEFAULT_OUT}, or {DEFAULT_CLEAN_OUT} "
            "with --clean)."
        ),
    ] = None,
    seed: Annotated[int, typer.Option(help="Seed: the same seed gives the same catalog.")] = (
        DEFAULT_SEED
    ),
    count: Annotated[int, typer.Option(min=1, help="Number of products.")] = DEFAULT_COUNT,
    clean: Annotated[
        bool, typer.Option("--clean", help="Plant no problems: a feed for judging the shopper.")
    ] = False,
) -> None:
    """Write a synthetic feed with planted problems, its answer key and spec images."""
    # `None` means "not given": the default folder depends on --clean.
    folder = out if out is not None else (DEFAULT_CLEAN_OUT if clean else DEFAULT_OUT)
    written = write_catalog(out=folder, seed=seed, count=count, clean=clean)
    typer.echo(f"Feed:       {written.feed}")
    typer.echo(f"Answer key: {written.answer_key} ({written.problem_count} planted problems)")
    typer.echo(f"Images:     {written.images} ({written.image_count} images)")


@app.command("scan")
def scan(
    feed: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="JSON Lines feed to scan.")
    ],
    answer_key: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Answer key to compare the findings with."),
    ] = None,
) -> None:
    """Report gaps and conflicts in a feed. Code only: calls no model."""
    try:
        key = read_answer_key(answer_key) if answer_key else None
        products = import_feed(feed)
    except (FeedError, AnswerKeyError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1) from error
    packs = load_packs()
    gaps = scan_feed_gaps(products, packs)
    conflicts = check_feed_conflicts(products, packs)
    lines = findings_report(gaps, conflicts)
    if key:
        lines += comparison_report(compare(expected_findings(key), findings_of(gaps, conflicts)))
    typer.echo("\n".join(lines))


@app.command("shop")
def shop(
    mission_id: Annotated[str, typer.Argument(help="The mission to run, such as shallow-washer.")],
    feed: Annotated[Path, typer.Option(help="JSON Lines feed the shopper searches.")] = (
        DEFAULT_OUT / "feed.jsonl"
    ),
    max_steps: Annotated[int, typer.Option(min=1, help="Most model calls the run may make.")] = (
        DEFAULT_MAX_STEPS
    ),
    store: StoreOption = DEFAULT_STORE_PATH,
    prompt_id: Annotated[
        str | None,
        typer.Option(
            "--prompt",
            help="The prompt version, such as shopper/v1 (default: shopper/v2 for the agent, "
            "workflow/v1 for the workflow).",
        ),
    ] = None,
    persona_id: Annotated[
        str | None,
        typer.Option("--persona", help="A shopping style, such as careful/v1 (default: none)."),
    ] = None,
    runner: Annotated[
        str,
        typer.Option(help="agent (the model chooses each step) or workflow (fixed steps)."),
    ] = "agent",
    effort: Annotated[
        str | None,
        typer.Option(
            help="Reasoning effort: low, medium or high (default: FEEDGAP_REASONING_EFFORT, or "
            "none, leaving the provider's default)."
        ),
    ] = None,
) -> None:
    """Run one AI shopper on a mission. Calls the configured persona model (one call per step)."""
    # Everything that can be wrong is checked first, so a bad mission, feed or setting never costs
    # a model call.
    if runner not in ("agent", "workflow"):
        _fail(f"Unknown runner {runner!r}. Give agent or workflow.")
    packs = load_packs()
    missions = load_missions(packs=packs)
    mission = missions.get(mission_id)
    if mission is None:
        _fail(f"There is no mission {mission_id!r}. Missions: {', '.join(missions)}.")
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    try:
        products = import_feed(feed)
        # Refuses a feed with several merchants, before any model call.
        view = FeedView.of(products, packs)
        settings = load_settings()
        if effort is not None:
            # `replace` returns a copy with one field changed: the option wins over the setting.
            settings = replace(
                settings, reasoning_effort=parse_reasoning_effort(effort, "--effort")
            )
        telemetry_settings = load_telemetry_settings()
        gateway_settings = load_gateway_settings()
        default_prompt = WORKFLOW_PROMPT_ID if runner == "workflow" else SHOPPER_PROMPT_ID
        prompt = load_prompt(prompt_id or default_prompt)
        if runner == "workflow":
            # Refuses a prompt without the plan and decide sections, before any model call.
            workflow_sections(prompt)
        persona = load_persona(persona_id) if persona_id is not None else None
        retrieval_settings = load_retrieval_settings()
        # A local model loads (and, the first time, downloads) here, before any chat model call.
        embedder = load_embedder(retrieval_settings)
        reranker = load_reranker(retrieval_settings)
        # Building the client sends no request; it fails here for a provider with no client yet.
        model = chat_model_for(Role.PERSONA, settings)
    except (FeedError, PromptError, PersonaError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    model_ref = settings.models[Role.PERSONA]
    search = search_description(embedder, reranker)
    prices = load_shipped_prices()
    budget = budget_description(
        gateway_settings.run_budget, prices.price_for(model_ref.provider, model_ref.model_id)
    )
    # A workflow run's steps are fixed, so `--max-steps` doesn't apply to it.
    steps = WORKFLOW_MAX_CALLS if runner == "workflow" else max_steps
    header = run_header(
        mission,
        model_ref,
        prompt.id,
        steps,
        search,
        persona_id,
        budget,
        runner,
        settings.reasoning_effort,
    )
    typer.echo("\n".join(header))
    tracing = setup_tracing(telemetry_settings)
    try:
        with log_to_file(store.parent / LOG_FILE_NAME, telemetry_settings.log_level):
            gateway = build_gateway(gateway_settings)
            if runner == "workflow":
                record = run_workflow(
                    model,
                    model_ref,
                    prompt,
                    mission,
                    view,
                    prices=prices,
                    telemetry=tracing.telemetry,
                    embedder=embedder,
                    reranker=reranker,
                    persona=persona,
                    gateway=gateway,
                    reasoning_effort=settings.reasoning_effort,
                )
            else:
                record = run_shopper(
                    model,
                    model_ref,
                    prompt,
                    mission,
                    view,
                    max_steps=max_steps,
                    prices=prices,
                    telemetry=tracing.telemetry,
                    embedder=embedder,
                    reranker=reranker,
                    persona=persona,
                    gateway=gateway,
                    reasoning_effort=settings.reasoning_effort,
                )
    finally:
        # Send the spans still queued, waiting at most a few seconds, even if the run raised.
        tracing.close()
    saved = _save(record, store)
    typer.echo("\n".join(run_report(record) + run_cost_lines(record)))
    if not saved:
        raise typer.Exit(code=1)
    # A shopper that finds nothing, or stops at its budget, still answered; only a failed model call
    # is a failed command.
    if record.outcome is Outcome.ERROR:
        raise typer.Exit(code=1)


@app.command("retrieval")
def retrieval(
    feed: Annotated[Path, typer.Option(help="JSON Lines feed to search.")] = (
        DEFAULT_OUT / "feed.jsonl"
    ),
    answer_key: Annotated[
        Path, typer.Option(help="Answer key that says which products are relevant.")
    ] = DEFAULT_OUT / "answer_key.json",
    missions: Annotated[
        Path | None,
        typer.Option(help="Missions file to use as queries (default: the shipped one)."),
    ] = None,
    k: Annotated[int, typer.Option("--k", min=1, help="How many results each metric reads.")] = 10,
) -> None:
    """Measure each search method, with each mission's request as the query. Calls no chat model.

    With FEEDGAP_EMBEDDINGS or FEEDGAP_RERANKER on, it runs the local models (downloading them
    the first time) and measures the methods that use them too.
    """
    for path, name in ((feed, "feed"), (answer_key, "answer key")):
        if not path.is_file():
            _fail(f"There is no {name} at {path}. Run `feedgap data generate` to make one.")
    packs = load_packs()
    try:
        products = import_feed(feed)
        key = read_answer_key(answer_key)
        loaded = load_missions(missions, packs)
        retrieval_settings = load_retrieval_settings()
        embedder = load_embedder(retrieval_settings)
        reranker = load_reranker(retrieval_settings)
    except (FeedError, AnswerKeyError, MissionError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    truth = Truth.of(products, key, packs)
    evaluation = evaluate(
        loaded.values(), products, truth, packs, k=k, embedder=embedder, reranker=reranker
    )
    embedding_model = embedder.model_name if embedder else None
    reranker_model = reranker.model_name if reranker else None
    typer.echo("\n".join(retrieval_report(evaluation, embedding_model, reranker_model)))


def _save(record: RunRecord, store: Path) -> bool:
    """Save `record` to the store; on failure say why on stderr and return False."""
    try:
        RunStore.open(store).save(record)
    except (RunStoreError, sqlite3.Error, OSError) as error:
        typer.echo(f"The run was not saved to the run store {store}: {error}", err=True)
        return False
    return True


@app.command("prices")
def prices() -> None:
    """Print FeedGap's model prices, to enter in Phoenix so it shows the same cost."""
    for line in prices_report(load_shipped_prices()):
        typer.echo(line)


# `invoke_without_command=True` runs this function for a plain `feedgap runs`; for
# `feedgap runs show`, Typer runs `show` instead and `invoked_subcommand` names it.
@runs_app.callback(invoke_without_command=True)
def runs(
    ctx: typer.Context,
    store: StoreOption = DEFAULT_STORE_PATH,
    by: Annotated[
        list[GroupField] | None,
        typer.Option(help="Group by this field; give it twice for two levels."),
    ] = None,
    since: Annotated[
        str | None, typer.Option(help="Runs started since: a number of days (28d) or a UTC date.")
    ] = None,
    outcome: Annotated[Outcome | None, typer.Option(help="Only runs with this outcome.")] = None,
    provider: Annotated[str | None, typer.Option(help="Only runs on this provider.")] = None,
    model: Annotated[str | None, typer.Option(help="Only runs with this model ID.")] = None,
    prompt: Annotated[str | None, typer.Option(help="Only runs with this prompt ID.")] = None,
    mission: Annotated[str | None, typer.Option(help="Only runs of this mission.")] = None,
    persona: Annotated[str | None, typer.Option(help="Only runs with this persona ID.")] = None,
    runner: Annotated[
        str | None, typer.Option(help="Only runs of this runner: agent or workflow.")
    ] = None,
    batch: Annotated[str | None, typer.Option(help="Only runs of this swarm batch.")] = None,
    merchant: Annotated[str | None, typer.Option(help="Only runs on this merchant's feed.")] = None,
    min_reasoning_tokens: Annotated[
        int | None, typer.Option(min=0, help="Only runs with at least this many reasoning tokens.")
    ] = None,
    min_call_seconds: Annotated[
        float | None, typer.Option(min=0, help="Only runs with a model call at least this long.")
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(
            help="Only runs with this reasoning effort, or default for runs that sent none."
        ),
    ] = None,
    max_steps: Annotated[
        int | None, typer.Option(min=1, help="Only runs with this step limit.")
    ] = None,
) -> None:
    """Totals over the stored runs the filters select, grouped by up to two fields."""
    if ctx.invoked_subcommand is not None:
        return
    fields = by or []
    if len(fields) > 2:
        _fail("Give --by at most twice.")
    effort_choices = (*REASONING_EFFORTS, DEFAULT_EFFORT)
    if effort is not None and effort not in effort_choices:
        _fail(f"Unknown effort {effort!r}. Give one of: {', '.join(effort_choices)}.")
    try:
        start = parse_since(since, now=utc_now()) if since is not None else None
    except ValueError as error:
        _fail(str(error))
    run_filter = RunFilter(
        since=start,
        outcome=outcome,
        provider=provider,
        model=model,
        prompt=prompt,
        mission=mission,
        persona=persona,
        runner=runner,
        batch=batch,
        merchant=merchant,
        min_reasoning_tokens=min_reasoning_tokens,
        min_call_seconds=min_call_seconds,
        effort=effort,
        max_steps=max_steps,
    )
    # A store that doesn't exist yet has no runs; reading it shouldn't create it.
    records = _open_store(store).select(run_filter) if store.exists() else ()
    typer.echo("\n".join(runs_report(records, fields)))


@app.command("losses")
def losses(
    batch: Annotated[str | None, typer.Option(help="Only runs of this swarm batch.")] = None,
    by: Annotated[
        list[LossGroup] | None,
        typer.Option(help="Group by this field; give it twice for two levels."),
    ] = None,
    feed: Annotated[Path, typer.Option(help="JSON Lines feed the runs searched.")] = (
        DEFAULT_OUT / "feed.jsonl"
    ),
    answer_key: Annotated[
        Path, typer.Option(help="Answer key with each product's true values.")
    ] = DEFAULT_OUT / "answer_key.json",
    store: StoreOption = DEFAULT_STORE_PATH,
) -> None:
    """Why products lose: each run's verdict and each product's loss class. Calls no model.

    Runs on another feed are left out, since their products' true values could differ.
    """
    fields = by or []
    if len(fields) > 2:
        _fail("Give --by at most twice.")
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    packs = load_packs()
    try:
        products = import_feed(feed)
        truth = read_truth(products, answer_key, packs)
        known = load_missions(packs=packs)
    except (FeedError, AnswerKeyMissing, MissionError) as error:
        _fail(str(error))
    # A store that doesn't exist yet has no runs; reading it shouldn't create it.
    records = _open_store(store).select(RunFilter(batch=batch)) if store.exists() else ()
    selection = judge_runs(records, known, truth, feed_fingerprint(products))
    typer.echo("\n".join(losses_report(selection, fields)))


@runs_app.command("show")
def show(
    run_id: Annotated[str, typer.Argument(help="The run's ID, as `feedgap shop` printed it.")],
    store: StoreOption = DEFAULT_STORE_PATH,
) -> None:
    """Print one stored run as `feedgap shop` printed it, with its trace ID and versions."""
    if not store.exists():
        _fail(f"No stored run has the ID {run_id!r}: there is no run store at {store}.")
    try:
        record = _open_store(store).load(run_id)
    except RunStoreError as error:
        _fail(str(error))
    lines = run_report(record) + run_cost_lines(record) + run_version_lines(record)
    typer.echo("\n".join(lines))


def _open_store(path: Path) -> RunStore:
    try:
        return RunStore.open(path)
    except RunStoreError as error:
        _fail(str(error))


# `NoReturn` tells pyright this function never returns, so after `_fail(...)` it knows the value
# checked just before (the mission, say) can't be None.
def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

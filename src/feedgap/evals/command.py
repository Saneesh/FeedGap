"""`feedgap evals`: measure shopper setups on the clean feed against the quality bar.

`feedgap evals sweep` is a swarm batch with two more dimensions, the reasoning effort and the step
limit. Its cells run setup by setup, cheapest-estimated first, and a setup whose failures already
put the bar out of reach is eliminated. A stopped sweep is finished with `feedgap swarm resume`.

`feedgap evals report` scores a batch's setups and recommends the cheapest that clears the bar.
`feedgap evals choose` records the human's choice in the chosen setup file, which CI checks.
`feedgap evals record` copies the chosen setup's replies from the response cache into the
recordings file, which `feedgap evals gate` replays in CI.
"""

import os
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import parse_model_ref
from feedgap.config.roles import Role
from feedgap.config.settings import REASONING_EFFORTS, load_settings
from feedgap.evals.bar import BarError, QualityBar, bar_path, load_bar
from feedgap.evals.chosen import (
    DEFAULT_COST_TOLERANCE,
    ChoiceError,
    ChosenEvalSet,
    ChosenSetup,
    choose,
    chosen_path,
    load_chosen,
    write_chosen,
)
from feedgap.evals.gate import RECORD_AGAIN, GateRun, annotations, check, clean_products
from feedgap.evals.recording import (
    Recorded,
    RecordingError,
    read_recordings,
    recordings_path,
    write_recordings,
)
from feedgap.evals.replay import (
    EvalFeed,
    PlaceholderChatModel,
    cell_label,
    eval_cells,
    run_eval_set,
)
from feedgap.evals.report import SetupResult, report_lines, setup_results
from feedgap.evals.scores import run_score
from feedgap.evals.setups import (
    DEFAULT_EFFORT_NAME,
    DEFAULT_GRID,
    EvalSetError,
    Grid,
    Setup,
    build_eval_set,
    clean_truth,
)
from feedgap.evals.sweep import setup_of
from feedgap.feed.identity import feed_fingerprint
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.gateway.build import build_gateway
from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import Gateway, Unrecorded
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.losses.classify import judge
from feedgap.losses.report import AnswerKeyMissing, judge_runs, read_truth
from feedgap.models.clients import chat_model_for
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import persona_ids
from feedgap.pricing.cost import total_cost
from feedgap.pricing.prices import load_shipped_prices
from feedgap.retrieval.local_models import load_embedder, load_reranker
from feedgap.retrieval.settings import load_retrieval_settings
from feedgap.runs.store import DEFAULT_STORE_PATH, BatchRecord, RunStore, RunStoreError
from feedgap.shop.agent import DEFAULT_MAX_STEPS, SHOPPER_PROMPT_ID, Outcome, RunRecord
from feedgap.shop.missions import Mission, MissionError, load_missions
from feedgap.shop.view import FeedView
from feedgap.swarm.command import prepare_batch, start_batch
from feedgap.swarm.plan import Cell, Plan, PlanError, choose_runners
from feedgap.synth.write import DEFAULT_CLEAN_OUT

evals_app = typer.Typer(
    no_args_is_help=True, help="Measure shopper setups on the clean feed against the quality bar."
)


def _names(values: tuple[object, ...]) -> str:
    return ",".join(DEFAULT_EFFORT_NAME if value is None else str(value) for value in values)


@evals_app.command("sweep")
def sweep(
    feed: Annotated[Path, typer.Option(help="The clean feed the shoppers search.")] = (
        DEFAULT_CLEAN_OUT / "feed.jsonl"
    ),
    answer_key: Annotated[
        Path, typer.Option(help="The clean feed's answer key, which judges every run.")
    ] = DEFAULT_CLEAN_OUT / "answer_key.json",
    runners: Annotated[
        str, typer.Option(help="Comma-separated runners: agent, workflow.")
    ] = ",".join(DEFAULT_GRID.runners),
    efforts: Annotated[
        str,
        typer.Option(help="Comma-separated reasoning efforts: low, medium, high, or default."),
    ] = _names(DEFAULT_GRID.efforts),
    max_steps: Annotated[
        str, typer.Option(help="Comma-separated step limits for the agent, such as 4,8.")
    ] = _names(DEFAULT_GRID.max_steps),
    personas: Annotated[
        str | None,
        typer.Option(help="Comma-separated persona IDs (default: every persona folder)."),
    ] = None,
    missions: Annotated[
        str, typer.Option(help="core, all, or comma-separated mission IDs.")
    ] = "core",
    repeats: Annotated[int, typer.Option(min=1, help="Runs of each persona and mission.")] = 1,
    prompt_id: Annotated[
        str, typer.Option("--prompt", help="The agent's prompt version, such as shopper/v2.")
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
        bool, typer.Option("--dry-run", help="Print the setups, requests and cost; run nothing.")
    ] = False,
) -> None:
    """Run every setup of the grid on the eval set, as one batch within the run and batch caps."""
    if not feed.is_file():
        _fail(f"There is no clean feed at {feed}. Run `feedgap data generate --clean` to make one.")
    grid = Grid(
        runners=_runners(runners),
        efforts=_efforts(efforts),
        max_steps=_max_steps(max_steps),
    )

    def plan_from(
        known: Mapping[str, Mission],
        model: str,
        feed_fingerprint: str,
        categories: Set[str],
        effort: str | None,
    ) -> tuple[Plan, str | None]:
        # The configured effort is not used: the grid names the efforts.
        try:
            truth = read_truth(import_feed(feed), answer_key, load_packs())
            eval_set = build_eval_set(
                known,
                truth,
                persona_ids(),
                personas=personas,
                missions_text=missions,
                repeats=repeats,
            )
        except (AnswerKeyMissing, EvalSetError) as error:
            raise PlanError(str(error)) from None
        plan = Plan(
            personas=eval_set.personas,
            missions=eval_set.missions,
            repeats=eval_set.repeats,
            runners=grid.runners,
            prompt_id=prompt_id,
            model=model,
            feed_fingerprint=feed_fingerprint,
            efforts=grid.efforts,
            max_steps=grid.max_steps,
            eliminates=True,
        )
        return plan, None

    setup = prepare_batch(feed, answer_key, prompt_id, plan_from)
    start_batch(
        setup,
        store=store,
        workers=workers,
        allow_unpriced=allow_unpriced,
        dry_run=dry_run,
        max_steps=max(grid.max_steps),
    )


# The options that name a batch and the clean feed and answer key it is judged against.
BatchOption = Annotated[str, typer.Option("--batch", help="The batch ID, as the sweep printed it.")]
FeedOption = Annotated[Path, typer.Option("--feed", help="The clean feed the batch ran on.")]
AnswerKeyOption = Annotated[
    Path, typer.Option("--answer-key", help="The clean feed's answer key, which judges every run.")
]
StoreOption = Annotated[Path, typer.Option("--store", help="The run store file.")]


@evals_app.command("report")
def report(
    batch_id: BatchOption,
    feed: FeedOption = DEFAULT_CLEAN_OUT / "feed.jsonl",
    answer_key: AnswerKeyOption = DEFAULT_CLEAN_OUT / "answer_key.json",
    store: StoreOption = DEFAULT_STORE_PATH,
) -> None:
    """Score each setup of a batch against the bar, and recommend the cheapest that clears it."""
    measured = _measure(batch_id, feed, answer_key, store)
    lines = report_lines(batch_id, measured.plan.model, measured.results, measured.bar)
    if measured.left_out:
        lines.insert(1, f"Left out: {measured.left_out}")
    typer.echo("\n".join(lines))


@evals_app.command("choose")
def choose_command(
    batch_id: BatchOption,
    setup_id: Annotated[
        str, typer.Option("--setup", help="The setup to choose, such as workflow/low/3.")
    ],
    feed: FeedOption = DEFAULT_CLEAN_OUT / "feed.jsonl",
    answer_key: AnswerKeyOption = DEFAULT_CLEAN_OUT / "answer_key.json",
    store: StoreOption = DEFAULT_STORE_PATH,
    tolerance: Annotated[
        float,
        typer.Option(
            min=0,
            help="How far the cost per completed mission may rise before CI fails, 0.1 = 10%.",
        ),
    ] = DEFAULT_COST_TOLERANCE,
) -> None:
    """Record a setup that cleared the bar as the chosen one, for CI's gate. Commit the file."""
    measured = _measure(batch_id, feed, answer_key, store)
    try:
        chosen = choose(
            measured.results,
            setup_id.strip().lower(),
            measured.bar,
            batch_id=batch_id,
            prompt_id=measured.plan.prompt_id,
            model=measured.plan.model,
            eval_set=ChosenEvalSet(
                personas=measured.plan.personas,
                missions=measured.plan.missions,
                repeats=measured.plan.repeats,
            ),
            feed_fingerprint=measured.plan.feed_fingerprint,
            cost_tolerance=tolerance,
        )
    except ChoiceError as error:
        _fail(str(error))
    path = chosen_path()
    write_chosen(path, chosen)
    typer.echo(f"Chose {chosen.setup.id} from batch {batch_id}, against {chosen.bar_id}.")
    typer.echo(f"Wrote {path}. Commit it: CI's gate checks the shopper against it.")


@evals_app.command("record")
def record(
    feed: Annotated[
        Path, typer.Option("--feed", help="The clean feed the setup was chosen on.")
    ] = DEFAULT_CLEAN_OUT / "feed.jsonl",
    allow_live: Annotated[
        bool,
        typer.Option(
            "--allow-live",
            help="Send calls missing from the cache to the model: a paid run, asked first.",
        ),
    ] = False,
) -> None:
    """Copy the chosen setup's replies from the response cache into the recordings file."""
    chosen = load_chosen(chosen_path())
    if chosen is None:
        _fail("No setup has been chosen yet. Run `feedgap evals choose` first.")
    eval_feed = _eval_feed(feed, chosen)
    gateway_settings = _gateway_settings()
    recorded: list[tuple[str, str, AIMessage]] = []

    def collect(key: str, call: CallContext, reply: AIMessage) -> None:
        recorded.append((call.run_id, key, reply))

    if allow_live:
        gateway, model, keep_going = _live(
            chosen, gateway_settings, len(eval_cells(chosen)), collect
        )
    else:
        # The response cache is the only source of replies: a call it lacks fails its run as
        # unrecorded, and no model is ever called.
        cache = ResponseCache(gateway_settings.cache_path)
        gateway = Gateway(replay=cache, on_reply=collect)
        model = PlaceholderChatModel()
        keep_going = None
    retrieval = load_retrieval_settings()
    runs = run_eval_set(
        chosen,
        eval_feed,
        gateway,
        model,
        embedder=load_embedder(retrieval),
        reranker=load_reranker(retrieval),
        keep_going=keep_going,
    )
    _check_complete(chosen, runs)
    labels = {record.run_id: cell_label(cell) for cell, record in runs}
    calls: dict[str, int] = {}
    items: list[Recorded] = []
    for run_id, key, reply in recorded:
        calls[run_id] = calls.get(run_id, 0) + 1
        items.append(Recorded(key, f"{labels[run_id]} call {calls[run_id]}", reply))
    path = recordings_path()
    try:
        count = write_recordings(path, items)
    except RecordingError as error:
        _fail(str(error))
    typer.echo(
        f"Recorded {count} calls from {len(runs)} runs of {chosen.setup.id} to {path}. "
        "Commit it with the chosen setup file."
    )


@evals_app.command("gate")
def gate() -> None:
    """Replay the chosen setup's recordings and fail if it no longer clears the bar at its cost.

    It needs no API key and no network: CI runs it after the tests.
    """
    chosen = load_chosen(chosen_path())
    if chosen is None:
        typer.echo("The gate passes: no setup chosen yet, so there is nothing to check.")
        return
    path = recordings_path()
    if not path.is_file():
        _gate_failed(
            [
                f"There are no recordings at {path} for the chosen setup {chosen.setup.id}. "
                "Run `feedgap evals record` and commit the file."
            ]
        )
    try:
        bar = load_bar(bar_path())
        packs = load_packs()
        missions = load_missions(packs=packs)
        recordings = read_recordings(path)
    except (BarError, MissionError, RecordingError) as error:
        _gate_failed([str(error)])
    if bar is None:
        _gate_failed(
            [
                f"There is no quality bar file, but {chosen.setup.id} was chosen against "
                f"{chosen.bar_id}. Restore {bar_path()}."
            ]
        )
    products = clean_products(packs)
    if FeedView.of(products, packs).fingerprint != chosen.feed_fingerprint:
        _gate_failed(
            [
                "The clean feed changed: the catalog the gate generates is not the one the setup "
                f"was chosen on, so the recordings no longer fit it. {RECORD_AGAIN}"
            ]
        )
    prices = load_shipped_prices()
    provider, _, model_id = chosen.setup.model.partition(":")
    retrieval = load_retrieval_settings()
    # One run at a time, every reply from the recordings, and a model that fails if called.
    runs = run_eval_set(
        chosen,
        EvalFeed(products, packs, missions, prices),
        Gateway(replay=recordings),
        PlaceholderChatModel(),
        embedder=load_embedder(retrieval),
        reranker=load_reranker(retrieval),
    )
    truth = clean_truth(products, packs)
    judged = [
        GateRun(cell, record, judge(record, missions[cell.mission_id], truth).verdict)
        for cell, record in runs
    ]
    outcome = check(chosen, bar, judged, prices.price_for(provider, model_id))
    typer.echo("\n".join(outcome.lines))
    if outcome.failures:
        _gate_failed(list(outcome.failures))
    typer.echo("The gate passes.")


def _gate_failed(failures: list[str]) -> NoReturn:
    """Print each failure, also as an annotation inside GitHub Actions, and exit 1."""
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for line in [*failures, *annotations(failures, in_actions=in_actions)]:
        typer.echo(line)
    raise typer.Exit(code=1)


def _eval_feed(feed: Path, chosen: ChosenSetup) -> EvalFeed:
    """The clean feed and what runs read with it; fails unless it is the setup's own feed."""
    if not feed.is_file():
        _fail(f"There is no clean feed at {feed}. Run `feedgap data generate --clean` to make one.")
    try:
        packs = load_packs()
        products = import_feed(feed)
        missions = load_missions(packs=packs)
    except (FeedError, MissionError) as error:
        _fail(str(error))
    if FeedView.of(products, packs).fingerprint != chosen.feed_fingerprint:
        _fail(
            f"{feed} is not the feed the setup was chosen on: its fingerprint differs. "
            "Give the clean feed the sweep ran on."
        )
    return EvalFeed(products, packs, missions, load_shipped_prices())


def _gateway_settings() -> GatewaySettings:
    try:
        return load_gateway_settings()
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))


def _live(
    chosen: ChosenSetup,
    settings: GatewaySettings,
    runs: int,
    collect: Callable[[str, CallContext, AIMessage], None],
) -> tuple[Gateway, BaseChatModel, Callable[[Sequence[RunRecord]], bool]]:
    """The gateway and model for a live recording, after the human confirms the paid run.
    Calls in the cache still come from it; the batch cap stops the recording."""
    typer.echo(
        f"Calls not in the response cache go live to {chosen.setup.model}: a paid run of up to "
        f"{runs} runs, capped at ${settings.run_budget} per run and ${settings.batch_budget} "
        "in all."
    )
    if not typer.confirm("Run it?", default=False):
        _fail("Nothing was recorded.")
    try:
        app_settings = load_settings()
        model_ref = parse_model_ref(chosen.setup.model, "the chosen setup's model")
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    # The chosen model and effort, whatever the settings name for everyday runs.
    persona_settings = replace(
        app_settings,
        models={**app_settings.models, Role.PERSONA: model_ref},
        reasoning_effort=chosen.setup.effort,
    )
    model = chat_model_for(Role.PERSONA, persona_settings)
    gateway = build_gateway(settings, on_reply=collect)

    def under_cap(done: Sequence[RunRecord]) -> bool:
        spent = total_cost(step.cost for run in done for step in run.steps) or Decimal(0)
        return spent < settings.batch_budget

    return gateway, model, under_cap


def _check_complete(chosen: ChosenSetup, runs: Sequence[tuple[Cell, RunRecord]]) -> None:
    """Fail, writing nothing, unless every cell ran to its end with no error."""
    for cell, run in runs:
        if run.outcome is not Outcome.ERROR:
            continue
        if run.error and run.error.startswith(Unrecorded.__name__):
            _fail(
                f"{cell_label(cell)}: call {len(run.steps) + 1} is not in the response cache, so "
                f"nothing was written and {recordings_path()} is unchanged. Run the chosen "
                "setup's sweep cells again, or give --allow-live for a paid live run."
            )
        _fail(f"{cell_label(cell)} ended in an error, so nothing was written: {run.error}")
    if len(runs) < len(eval_cells(chosen)):
        _fail(f"The batch cap was reached after {len(runs)} runs, so nothing was written.")


@dataclass(frozen=True)
class _Measured:
    """A batch judged and scored: its record, plan, the bar and each setup's results. `left_out`
    says which runs couldn't be judged, or is empty."""

    batch: BatchRecord
    plan: Plan
    bar: QualityBar | None
    results: tuple[SetupResult, ...]
    left_out: str


def _measure(batch_id: str, feed: Path, answer_key: Path, store_path: Path) -> _Measured:
    """Judge every saved run of the batch against the clean answer key and score each setup. It
    reads only the store and files: no model is built."""
    if not store_path.is_file():
        _fail(f"There is no run store at {store_path}. Run `feedgap evals sweep` first.")
    if not feed.is_file():
        _fail(f"There is no clean feed at {feed}. Run `feedgap data generate --clean` to make one.")
    try:
        bar = load_bar(bar_path())
        store = RunStore.open(store_path)
        batch = store.load_batch(batch_id)
        plan = Plan.from_mapping(batch.plan)
        packs = load_packs()
        products = import_feed(feed)
        truth = read_truth(products, answer_key, packs)
        missions = load_missions(packs=packs)
    except (BarError, RunStoreError, PlanError, FeedError, AnswerKeyMissing, MissionError) as error:
        _fail(str(error))
    selection = judge_runs(store.batch_runs(batch_id), missions, truth, feed_fingerprint(products))
    provider, _, model_id = plan.model.partition(":")
    price = load_shipped_prices().price_for(provider, model_id)
    # Each setup's planned cells, in the plan's order.
    planned: dict[Setup, int] = {}
    for cell in plan.cells():
        planned[setup_of(cell)] = planned.get(setup_of(cell), 0) + 1
    scored = [
        (_setup_of_run(judged.record), run_score(judged, price)) for judged in selection.judged
    ]
    results = setup_results(planned, scored, bar, eliminates=plan.eliminates)
    return _Measured(
        batch, plan, bar, results, _left_out(selection.other_feed, selection.unknown_mission)
    )


def _setup_of_run(record: RunRecord) -> Setup:
    """The setup a saved run ran with. A run from before stage 6 recorded no step limit: it ran
    with the default."""
    return Setup.of(record.runner, record.reasoning_effort, record.max_steps or DEFAULT_MAX_STEPS)


def _left_out(other_feed: int, unknown_mission: int) -> str:
    parts: list[str] = []
    if other_feed:
        parts.append(f"{other_feed} runs on another feed")
    if unknown_mission:
        parts.append(f"{unknown_mission} runs of unknown missions")
    return ", ".join(parts)


def _runners(text: str) -> tuple[str, ...]:
    try:
        return tuple(
            dict.fromkeys(runner for item in _items(text) for runner in choose_runners(item))
        )
    except PlanError as error:
        _fail(str(error))


def _efforts(text: str) -> tuple[str | None, ...]:
    """The efforts `--efforts` names; `default` sends none."""
    known = (*REASONING_EFFORTS, DEFAULT_EFFORT_NAME)
    efforts: list[str | None] = []
    for item in _items(text):
        if item not in known:
            _fail(f"Unknown reasoning effort {item!r}. Give any of: {', '.join(known)}.")
        efforts.append(None if item == DEFAULT_EFFORT_NAME else item)
    return tuple(dict.fromkeys(efforts)) or _fail("Give at least one reasoning effort.")


def _max_steps(text: str) -> tuple[int, ...]:
    steps: list[int] = []
    for item in _items(text):
        if not item.isdigit() or int(item) < 1:
            _fail(f"Max steps must be whole numbers of at least 1, got {item!r}.")
        steps.append(int(item))
    return tuple(dict.fromkeys(steps)) or _fail("Give at least one step limit.")


def _items(text: str) -> tuple[str, ...]:
    return tuple(item.strip().lower() for item in text.split(",") if item.strip())


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

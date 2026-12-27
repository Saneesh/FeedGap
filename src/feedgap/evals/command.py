"""`feedgap evals`: measure shopper setups on the clean feed against the quality bar.

`feedgap evals sweep` is a swarm batch with two more dimensions, the reasoning effort and the step
limit. Its cells run setup by setup, cheapest-estimated first, and a setup whose failures already
put the bar out of reach is eliminated. A stopped sweep is finished with `feedgap swarm resume`.

`feedgap evals report` scores a batch's setups and recommends the cheapest that clears the bar.
`feedgap evals choose` records the human's choice in the chosen setup file, which CI checks.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.config.settings import REASONING_EFFORTS
from feedgap.evals.bar import BarError, QualityBar, bar_path, load_bar
from feedgap.evals.chosen import (
    DEFAULT_COST_TOLERANCE,
    ChoiceError,
    choose,
    chosen_path,
    write_chosen,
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
)
from feedgap.evals.sweep import setup_of
from feedgap.feed.identity import feed_fingerprint
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.losses.report import AnswerKeyMissing, judge_runs, read_truth
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import persona_ids
from feedgap.pricing.prices import load_shipped_prices
from feedgap.runs.store import DEFAULT_STORE_PATH, BatchRecord, RunStore, RunStoreError
from feedgap.shop.agent import DEFAULT_MAX_STEPS, SHOPPER_PROMPT_ID, RunRecord
from feedgap.shop.missions import Mission, MissionError, load_missions
from feedgap.swarm.command import prepare_batch, start_batch
from feedgap.swarm.plan import Plan, PlanError, choose_runners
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
            cost_tolerance=tolerance,
        )
    except ChoiceError as error:
        _fail(str(error))
    path = chosen_path()
    write_chosen(path, chosen)
    typer.echo(f"Chose {chosen.setup.id} from batch {batch_id}, against {chosen.bar_id}.")
    typer.echo(f"Wrote {path}. Commit it: CI's gate checks the shopper against it.")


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

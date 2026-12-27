"""`feedgap evals`: measure shopper setups on the clean feed against the quality bar.

`feedgap evals sweep` is a swarm batch with two more dimensions, the reasoning effort and the step
limit. Its cells run setup by setup, cheapest-estimated first, and a setup whose failures already
put the bar out of reach is eliminated. A stopped sweep is finished with `feedgap swarm resume`.
"""

from collections.abc import Mapping, Set
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.config.settings import REASONING_EFFORTS
from feedgap.evals.setups import (
    DEFAULT_EFFORT_NAME,
    DEFAULT_GRID,
    EvalSetError,
    Grid,
    build_eval_set,
)
from feedgap.feed.jsonl import import_feed
from feedgap.losses.report import AnswerKeyMissing, read_truth
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import persona_ids
from feedgap.runs.store import DEFAULT_STORE_PATH
from feedgap.shop.agent import SHOPPER_PROMPT_ID
from feedgap.shop.missions import Mission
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

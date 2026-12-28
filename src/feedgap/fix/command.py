"""`feedgap fix`: propose a value, with evidence, for each field the gap scan finds unusable.

Everything that can be wrong (the feed, its merchants, the settings, the proposals file) is checked
before the first model call, so a mistake never costs one. Jobs run one at a time: on the free
tier, the daily request limit sets the pace, not concurrency (design.md, decision 9).
"""

from decimal import Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.config.errors import ConfigError
from feedgap.config.settings import load_settings
from feedgap.feed.identity import single_merchant
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.fix.jobs import FixJob, fix_jobs
from feedgap.fix.loop import JobResult, Outcome, RoleModel, role_models, run_fix_job
from feedgap.fix.proposals import (
    DEFAULT_PROPOSALS,
    ProposalsError,
    append_result,
    done_jobs,
    read_proposals,
)
from feedgap.gateway.build import build_gateway
from feedgap.gateway.retry import RateLimited
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.models.clients import chat_model_for
from feedgap.packs.pack import load_packs
from feedgap.packs.units import plain
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.pricing.prices import load_shipped_prices
from feedgap.telemetry.settings import load_telemetry_settings
from feedgap.telemetry.tracing import setup_tracing


def fix(
    feed: Annotated[Path, typer.Argument(help="The JSON Lines feed to find missing values for.")],
    out: Annotated[
        Path, typer.Option(help="The proposals file, appended to and resumed from.")
    ] = DEFAULT_PROPOSALS,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Run only this many of the jobs not done yet.")
    ] = None,
) -> None:
    """Propose each missing value from the listing's text. Calls the fixer and critic models."""
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    packs = load_packs()
    try:
        products = import_feed(feed)
        # A fix run is for one merchant's feed, as a shopper run is.
        single_merchant(products)
        lines = read_proposals(out)
        settings = load_settings()
        gateway_settings = load_gateway_settings()
        telemetry_settings = load_telemetry_settings()
        # Building the clients sends no request; it fails here for a provider with no client yet.
        fixer, critic = role_models(settings, chat_model_for)
    except FeedError as error:
        _fail(str(error))
    except ProposalsError as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    by_id = {product.product_id: product for product in products}
    done = done_jobs(lines)
    waiting = [job for job in fix_jobs(products, packs) if _key(job) not in done]
    todo = waiting[:limit] if limit else waiting
    prices = load_shipped_prices()
    typer.echo("\n".join(_header(len(todo), len(done), out, fixer, critic, gateway_settings)))
    # The run's cap can only be kept when every call's cost is known.
    priced = all(prices.price_for(role.ref.provider, role.ref.model_id) for role in (fixer, critic))
    tracing = setup_tracing(telemetry_settings)
    results: list[JobResult] = []
    stop: str | None = None
    try:
        gateway = build_gateway(gateway_settings)
        tracer = tracing.provider.get_tracer("feedgap")
        spent = Decimal(0)
        for number, job in enumerate(todo, start=1):
            stop = _cap_stop(spent, gateway_settings) if priced else None
            if stop:
                break
            product = by_id[job.product_id]
            try:
                result = run_fix_job(
                    job,
                    product,
                    packs[product.category],
                    fixer=fixer,
                    critic=critic,
                    gateway=gateway,
                    prices=prices,
                    tracer=tracer,
                )
            except RateLimited as limited:
                # The job in progress isn't written, so running again redoes it.
                stop = f"{limited}\nFinish it later with: feedgap fix {feed} --out {out}"
                break
            append_result(out, result)
            results.append(result)
            spent += _cost(result) or Decimal(0)
            typer.echo(f"[{number}/{len(todo)}] {_job_line(result)}")
    finally:
        # Send the spans still queued, waiting at most a few seconds, even if a job raised.
        tracing.close()
    typer.echo("\n".join(_summary(results, out)))
    if stop:
        _fail(stop)


def _cap_stop(spent: Decimal, settings: GatewaySettings) -> str | None:
    """Why the next job may not start: it could take the run past its cap. None when it may.

    A job may cost up to the job cap, so it starts only when that still fits, as a swarm cell
    does: the run never passes its cap, and no job is cut off part way.
    """
    if spent + settings.run_budget <= settings.batch_budget:
        return None
    return (
        f"The run cap of ${settings.batch_budget} is reached: ${decimal_text(spent)} spent, and "
        f"the next job may cost up to ${settings.run_budget}. Raise FEEDGAP_BATCH_BUDGET to run "
        "the rest."
    )


def _header(
    todo: int,
    done: int,
    out: Path,
    fixer: RoleModel,
    critic: RoleModel,
    settings: GatewaySettings,
) -> list[str]:
    jobs = "job" if todo == 1 else "jobs"
    run_budget = settings.run_budget
    batch_budget = settings.batch_budget
    return [
        f"Fix run: {todo} {jobs} to run, {done} already done ({out})",
        f"Fixer:   {_model(fixer)}, prompt {fixer.prompt.id}",
        f"Critic:  {_model(critic)}, prompt {critic.prompt.id}",
        f"Caps:    ${run_budget} per job, ${batch_budget} per run",
    ]


def _job_line(result: JobResult) -> str:
    job = result.job
    text = f"{job.product_id} {job.field.replace('_', ' ')}: {result.outcome.value}"
    if result.claim is not None:
        text += f" {plain(result.claim.value)} {result.claim.unit}"
    if result.error is not None:
        text += f" ({result.error})"
    cost = _cost(result)
    return f"{text}, {'$' + decimal_text(cost) if cost is not None else 'cost unknown'}"


def _summary(results: list[JobResult], out: Path) -> list[str]:
    counts = {outcome: 0 for outcome in Outcome}
    for result in results:
        counts[result.outcome] += 1
    outcomes = ", ".join(f"{outcome.value} {count}" for outcome, count in counts.items())
    cost = total_cost(_cost(result) for result in results) if results else None
    return [
        f"Outcomes: {outcomes}",
        f"Cost:     {'$' + decimal_text(cost) if cost is not None else 'unknown'}",
        f"Written:  {out}",
    ]


def _cost(result: JobResult) -> Decimal | None:
    """What the job's calls cost; None when any call's cost isn't known (an unpriced model)."""
    return total_cost(call.cost for each in result.rounds for call in each.calls)


def _model(role: RoleModel) -> str:
    return f"{role.ref.provider}:{role.ref.model_id}"


def _key(job: FixJob) -> tuple[str, str, str]:
    return (job.merchant_id, job.product_id, job.field)


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

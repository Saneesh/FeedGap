"""`feedgap fix`: propose a value, with evidence, for each field the gap scan finds unusable.

Everything that can be wrong (the feed, its merchants, the settings, the proposals file) is checked
before the first model call, so a mistake never costs one. Jobs run one at a time: on the free
tier, the daily request limit sets the pace, not concurrency (design.md, decision 9).
"""

from collections.abc import Mapping
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from feedgap.catalog.product import Product
from feedgap.config.errors import ConfigError
from feedgap.config.settings import load_settings
from feedgap.feed.identity import single_merchant
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.fix.claim import Claim
from feedgap.fix.critic import critic_messages
from feedgap.fix.fixer import fixer_messages
from feedgap.fix.jobs import FixJob, fix_jobs
from feedgap.fix.loop import (
    MAX_ROUNDS,
    JobResult,
    Outcome,
    RoleModel,
    role_models,
    run_fix_job,
    submit_answer_tool,
    submit_verdict_tool,
)
from feedgap.fix.proposals import (
    DEFAULT_PROPOSALS,
    ProposalsError,
    append_result,
    done_jobs,
    read_proposals,
)
from feedgap.fix.report import compare_with_key, cost_report, key_lines
from feedgap.gateway.budget import most_call_cost
from feedgap.gateway.build import build_gateway
from feedgap.gateway.retry import RateLimited
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.models.clients import MAX_OUTPUT_TOKENS, chat_model_for
from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.packs.units import plain
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.pricing.prices import PriceFile, load_shipped_prices
from feedgap.swarm.plan import days_needed
from feedgap.synth.answer_key import AnswerKeyError, read_answer_key
from feedgap.telemetry.fingerprints import tools_chars
from feedgap.telemetry.settings import load_telemetry_settings
from feedgap.telemetry.tracing import setup_tracing


def fix(
    feed: Annotated[
        Path | None, typer.Argument(help="The JSON Lines feed to find missing values for.")
    ] = None,
    out: Annotated[
        Path, typer.Option(help="The proposals file, appended to and resumed from.")
    ] = DEFAULT_PROPOSALS,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Run only this many of the jobs not done yet.")
    ] = None,
    answer_key: Annotated[
        Path | None,
        typer.Option(help="Count right and wrong proposals against a generated answer key."),
    ] = None,
    dry_run: Annotated[
        bool, typer.Option(help="List the jobs and estimate calls and cost; call no model.")
    ] = False,
    report: Annotated[
        Path | None,
        typer.Option(help="Print the outcomes and costs of a proposals file; call no model."),
    ] = None,
) -> None:
    """Propose each missing value from the listing's text. Calls the fixer and critic models."""
    if report is not None:
        try:
            typer.echo("\n".join(cost_report(read_proposals(report))))
        except ProposalsError as error:
            _fail(str(error))
        return
    if feed is None:
        _fail("Give a feed to fix, or --report with a proposals file.")
    if not feed.is_file():
        _fail(f"There is no feed at {feed}. Run `feedgap data generate` to make one.")
    packs = load_packs()
    try:
        products = import_feed(feed)
        # A fix run is for one merchant's feed, as a shopper run is.
        single_merchant(products)
        lines = read_proposals(out)
        key = read_answer_key(answer_key) if answer_key else None
        settings = load_settings()
        gateway_settings = load_gateway_settings()
        telemetry_settings = load_telemetry_settings()
        # Building the clients sends no request; it fails here for a provider with no client yet.
        fixer, critic = role_models(settings, chat_model_for)
    except FeedError as error:
        _fail(str(error))
    except (ProposalsError, AnswerKeyError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    by_id = {product.product_id: product for product in products}
    done = done_jobs(lines)
    waiting = [job for job in fix_jobs(products, packs) if _key(job) not in done]
    todo = waiting[:limit] if limit else waiting
    prices = load_shipped_prices()
    if dry_run:
        products_of = [by_id[job.product_id] for job in todo]
        typer.echo(
            "\n".join(
                dry_run_lines(todo, products_of, packs, fixer, critic, prices, gateway_settings)
            )
        )
        return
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
    if key is not None:
        # Every job in the file, so a run resumed over several days is compared whole.
        typer.echo("\n".join(key_lines(compare_with_key(read_proposals(out), key))))
    if stop:
        _fail(stop)


def dry_run_lines(
    todo: list[FixJob],
    products: list[Product],
    packs: Mapping[str, CategoryPack],
    fixer: RoleModel,
    critic: RoleModel,
    prices: PriceFile,
    settings: GatewaySettings,
) -> list[str]:
    """The jobs a run would do, the most calls and cost they could take, and the free-tier days.

    Each job can make at most 4 calls: two rounds of a Fixer and a Critic call. The cost bound
    prices each call at its estimated input plus the full output cap, as the budget check does,
    with round 2's input counted as twice round 1's (it repeats round 1 and adds the reasons).
    """
    calls = MAX_ROUNDS * 2 * len(todo)
    jobs = "job" if len(todo) == 1 else "jobs"
    lines = [f"Dry run: {len(todo)} {jobs}, at most {calls} calls"]
    lines += [f"  {job.product_id} {job.field} ({job.gap_kind.value})" for job in todo]
    lines.append(f"Cost:     {_most_cost_text(todo, products, packs, fixer, critic, prices)}")
    days = days_needed(calls, settings.rate_rpd)
    day_word = "day" if days == 1 else "days"
    lines.append(
        f"Requests: at most {calls}, {days} {day_word} at {settings.rate_rpd} requests a day"
    )
    lines.append("No model was called and nothing was written.")
    return lines


def _most_cost_text(
    todo: list[FixJob],
    products: list[Product],
    packs: Mapping[str, CategoryPack],
    fixer: RoleModel,
    critic: RoleModel,
    prices: PriceFile,
) -> str:
    fixer_price = prices.price_for(fixer.ref.provider, fixer.ref.model_id)
    critic_price = prices.price_for(critic.ref.provider, critic.ref.model_id)
    if fixer_price is None or critic_price is None:
        unpriced = fixer if fixer_price is None else critic
        return f"not known: {_model(unpriced)} has no price"
    answer_chars = tools_chars((submit_answer_tool(),))
    verdict_chars = tools_chars((submit_verdict_tool(),))
    total = Decimal(0)
    for job, product in zip(todo, products, strict=True):
        spec = packs[product.category].field(job.field)
        first = fixer_messages(fixer.prompt, spec, product)
        # The longest quote a claim could have: the whole description.
        claim = Claim(
            value=Decimal(0), unit=spec.unit, source="description", quote=product.description
        )
        judged = critic_messages(critic.prompt, spec, claim, product)
        for messages, chars, price in (
            (first, answer_chars, fixer_price),
            ((*first, *first), answer_chars, fixer_price),
            (judged, verdict_chars, critic_price),
            (judged, verdict_chars, critic_price),
        ):
            total += most_call_cost(
                messages, tools_chars=chars, max_output_tokens=MAX_OUTPUT_TOKENS, price=price
            )
    # Rounded up, so the bound stays a bound.
    rounded = total.quantize(Decimal("0.0001"), ROUND_CEILING)
    return f"at most ${decimal_text(rounded)} at today's prices"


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
    # No finished job means nothing was spent or written: say so, rather than "unknown" and a
    # file name that may not exist (seen when a daily limit stopped the very first call).
    cost = total_cost(_cost(result) for result in results) if results else Decimal(0)
    return [
        f"Outcomes: {outcomes}",
        f"Cost:     {'$' + decimal_text(cost) if cost is not None else 'unknown'}",
        f"Written:  {out}" if results else "Written:  nothing, no job finished",
    ]


def _cost(result: JobResult) -> Decimal | None:
    """What the job's calls cost; None when any call's cost isn't known (an unpriced model).

    A job that ended before its first call cost nothing, so it is $0, not unknown."""
    calls = [call for each in result.rounds for call in each.calls]
    return total_cost(call.cost for call in calls) if calls else Decimal(0)


def _model(role: RoleModel) -> str:
    return f"{role.ref.provider}:{role.ref.model_id}"


def _key(job: FixJob) -> tuple[str, str, str]:
    return (job.merchant_id, job.product_id, job.field)


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code=1)

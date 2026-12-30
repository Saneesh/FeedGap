"""`feedgap fix`: propose a value, with evidence, for each field the gap scan finds unusable.

Everything that can be wrong (the feed, its merchants, the settings, the proposals file) is checked
before the first model call, so a mistake never costs one. Jobs run one at a time: on the free
tier, the daily request limit sets the pace, not concurrency (design.md, decision 9).

`--images` (stage 8) is the image pass: it reads the text pass's results and runs each job the text
pass ended `not_found`, with the spec image transcribed first, into its own file. It also checks,
before any call, that the text results exist and that the `vision` role's model reads images.
"""

from collections.abc import Mapping
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from langchain_core.messages import BaseMessage

from feedgap.catalog.product import Product
from feedgap.config.errors import ConfigError
from feedgap.config.roles import Role
from feedgap.config.settings import Settings, load_settings
from feedgap.feed.identity import single_merchant
from feedgap.feed.jsonl import FeedError, import_feed
from feedgap.fix.claim import Claim
from feedgap.fix.critic import critic_messages, image_critic_messages
from feedgap.fix.fixer import fixer_messages
from feedgap.fix.jobs import FixJob, fix_jobs, image_jobs
from feedgap.fix.loop import (
    MAX_ROUNDS,
    ImageRoles,
    JobResult,
    Outcome,
    RoleModel,
    image_role_models,
    role_models,
    run_fix_job,
    submit_answer_tool,
    submit_verdict_tool,
)
from feedgap.fix.proposals import (
    DEFAULT_IMAGE_PROPOSALS,
    DEFAULT_PROPOSALS,
    ProposalLine,
    ProposalsError,
    append_result,
    done_jobs,
    read_proposals,
)
from feedgap.fix.report import compare_with_key, cost_report, key_lines
from feedgap.fix.vision import NoImage, Transcript, spec_image, transcription_messages
from feedgap.gateway.budget import most_call_cost
from feedgap.gateway.build import build_gateway
from feedgap.gateway.estimate import CHARS_PER_TOKEN, estimated_input_tokens, image_tokens_for
from feedgap.gateway.retry import RateLimited
from feedgap.gateway.settings import GatewaySettings, load_gateway_settings
from feedgap.models.clients import MAX_OUTPUT_TOKENS, chat_model_for, check_role_capabilities
from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.packs.units import plain
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.pricing.prices import ModelPrice, PriceFile, load_shipped_prices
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
        Path | None,
        typer.Option(
            help=f"The proposals file, appended to and resumed from (default: {DEFAULT_PROPOSALS}, "
            f"or {DEFAULT_IMAGE_PROPOSALS} with --images)."
        ),
    ] = None,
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
    images: Annotated[
        bool,
        typer.Option(
            "--images",
            help="Read the spec image for each job the text pass ended not found. Also calls the "
            "vision model.",
        ),
    ] = False,
    text_results: Annotated[
        Path, typer.Option(help="With --images: the text pass's proposals file to take jobs from.")
    ] = DEFAULT_PROPOSALS,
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
    if out is None:
        out = DEFAULT_IMAGE_PROPOSALS if images else DEFAULT_PROPOSALS
    packs = load_packs()
    image_roles: ImageRoles | None = None
    try:
        products = import_feed(feed)
        # A fix run is for one merchant's feed, as a shopper run is.
        single_merchant(products)
        text_lines = _text_results(text_results, feed) if images else ()
        lines = read_proposals(out)
        key = read_answer_key(answer_key) if answer_key else None
        settings = load_settings()
        gateway_settings = load_gateway_settings()
        telemetry_settings = load_telemetry_settings()
        # Building the clients sends no request; it fails here for a provider with no client yet.
        if images:
            image_roles = _image_roles(settings)
            fixer, critic = image_roles.fixer, image_roles.critic
        else:
            fixer, critic = role_models(settings, chat_model_for)
    except FeedError as error:
        _fail(str(error))
    except (ProposalsError, AnswerKeyError) as error:
        _fail(str(error))
    except ConfigError as error:
        _fail("\n".join(["Configuration problems:", *(f"  - {p}" for p in error.problems)]))
    by_id = {product.product_id: product for product in products}
    jobs = image_jobs(text_lines) if images else fix_jobs(products, packs)
    _check_in_feed(jobs, by_id, text_results)
    done = done_jobs(lines)
    waiting = [job for job in jobs if _key(job) not in done]
    todo = waiting[:limit] if limit else waiting
    prices = load_shipped_prices()
    image = image_roles.image_pass(feed) if image_roles else None
    if dry_run and image_roles is not None:
        products_of = [by_id[job.product_id] for job in todo]
        typer.echo(
            "\n".join(
                image_dry_run_lines(
                    todo, products_of, packs, image_roles, feed, prices, gateway_settings
                )
            )
        )
        return
    if dry_run:
        products_of = [by_id[job.product_id] for job in todo]
        typer.echo(
            "\n".join(
                dry_run_lines(todo, products_of, packs, fixer, critic, prices, gateway_settings)
            )
        )
        return
    header = _header(len(todo), len(done), out, fixer, critic, gateway_settings)
    if image_roles is not None:
        header = _image_header(header, text_results, image_roles)
    typer.echo("\n".join(header))
    # The run's cap can only be kept when every call's cost is known.
    called = (fixer, critic) if image is None else (fixer, critic, image.transcriber, image.critic)
    priced = all(prices.price_for(role.ref.provider, role.ref.model_id) for role in called)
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
                    image=image,
                )
            except RateLimited as limited:
                # The job in progress isn't written, so running again redoes it.
                again = _again(feed, out, text_results if images else None)
                stop = f"{limited}\nFinish it later with: {again}"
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


def _text_results(path: Path, feed: Path) -> tuple[ProposalLine, ...]:
    """The text pass's lines, for `--images`; fails before any call when there are none."""
    if not path.is_file():
        _fail(
            f"There are no text results at {path}. Run `feedgap fix {feed}` first: the image "
            "pass takes the jobs it ended not found."
        )
    return read_proposals(path)


def _image_roles(settings: Settings) -> ImageRoles:
    """The image pass's roles. The vision role is checked here too, so the check holds whatever
    builds the clients (the tests pass fakes)."""
    check_role_capabilities(Role.VISION, settings.models[Role.VISION])
    return image_role_models(settings, chat_model_for)


def _check_in_feed(
    jobs: tuple[FixJob, ...], by_id: Mapping[str, Product], text_results: Path
) -> None:
    """Every job's product must be in the feed: text results from another feed fail here."""
    missing = sorted({job.product_id for job in jobs if job.product_id not in by_id})
    if missing:
        _fail(
            f"The text results at {text_results} name products this feed doesn't have: "
            f"{', '.join(missing)}. Give the feed they were made from."
        )


def _again(feed: Path, out: Path, text_results: Path | None) -> str:
    """The command that resumes this run."""
    if text_results is None:
        return f"feedgap fix {feed} --out {out}"
    command = f"feedgap fix {feed} --images --out {out}"
    if text_results != DEFAULT_PROPOSALS:
        command += f" --text-results {text_results}"
    return command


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


# The most calls one image job makes, by kind: one transcription, then two rounds of a Fixer and a
# Critic call. The Critic is the image Critic, on the vision model, for a claim from the image.
_TRANSCRIPTIONS = 1
_FIXER_CALLS = MAX_ROUNDS
_CRITIC_CALLS = MAX_ROUNDS


def image_dry_run_lines(
    todo: list[FixJob],
    products: list[Product],
    packs: Mapping[str, CategoryPack],
    roles: ImageRoles,
    feed: Path,
    prices: PriceFile,
    settings: GatewaySettings,
) -> list[str]:
    """The image pass's jobs and its bounds, per model, since Groq limits each model separately.

    The vision model makes a job's transcription and its image Critic calls; the fixer model its
    Fixer calls. A claim from the listing's text goes to the text Critic instead, which moves up to
    two of the job's requests to that model; the job's total is the same either way. The vision
    tokens (images at the model's image tokens, plus each call's output cap) are given against the
    free tier's daily token limit, which no setting here enforces.
    """
    count = len(todo)
    vision_requests = (_TRANSCRIPTIONS + _CRITIC_CALLS) * count
    fixer_requests = _FIXER_CALLS * count
    jobs = "image job" if count == 1 else "image jobs"
    lines = [f"Dry run: {count} {jobs}, at most {vision_requests + fixer_requests} calls"]
    lines += [f"  {job.product_id} {job.field} ({job.gap_kind.value})" for job in todo]
    bound = _image_bound(todo, products, packs, roles, feed, prices)
    lines.append(f"Cost:     {bound.cost_text}")
    vision = _model(roles.transcriber)
    critic = _model(roles.critic)
    lines += [
        f"Requests: {vision} at most {vision_requests} ({_TRANSCRIPTIONS * count} transcriptions, "
        f"{_CRITIC_CALLS * count} image Critic calls), {_days(vision_requests, settings)}",
        f"          {_model(roles.fixer)} at most {fixer_requests} (Fixer calls), "
        f"{_days(fixer_requests, settings)}",
        f"          A claim from the listing's text is judged by the text Critic ({critic}), "
        "moving up to 2 of a job's requests off the vision model.",
        f"Vision tokens: at most {bound.vision_tokens:,} (each image at its image tokens, plus "
        "each call's output cap)",
        "No model was called and nothing was written.",
    ]
    return lines


def _days(requests: int, settings: GatewaySettings) -> str:
    days = days_needed(requests, settings.rate_rpd)
    return f"{days} {'day' if days == 1 else 'days'} at {settings.rate_rpd} requests a day"


class _ImageBound:
    """The image pass's cost bound as text, and the most vision tokens it could use."""

    def __init__(self, cost_text: str, vision_tokens: int) -> None:
        self.cost_text = cost_text
        self.vision_tokens = vision_tokens


def _image_bound(
    todo: list[FixJob],
    products: list[Product],
    packs: Mapping[str, CategoryPack],
    roles: ImageRoles,
    feed: Path,
    prices: PriceFile,
) -> _ImageBound:
    """Each call priced at its estimated input plus the output cap, as the budget check does.

    The transcript isn't known before the run, so the Fixer's is taken as long as a reply can be
    (the output cap, at three characters a token). Each Critic call is priced at the dearer of the
    image Critic and the text Critic. A product whose image is missing makes no call.
    """
    vision_ref = roles.transcriber.ref
    image_tokens = image_tokens_for(vision_ref)
    longest = Transcript(text="x" * (CHARS_PER_TOKEN * MAX_OUTPUT_TOKENS))
    answer_chars = tools_chars((submit_answer_tool(image_job=True),))
    verdict_chars = tools_chars((submit_verdict_tool(),))
    vision_price, fixer_price, critic_price = (
        prices.price_for(role.ref.provider, role.ref.model_id)
        for role in (roles.transcriber, roles.fixer, roles.critic)
    )
    unpriced = next(
        (
            role
            for role, price in (
                (roles.transcriber, vision_price),
                (roles.fixer, fixer_price),
                (roles.critic, critic_price),
            )
            if price is None
        ),
        None,
    )
    total = Decimal(0)
    tokens = 0
    for job, product in zip(todo, products, strict=True):
        image = spec_image(product, feed)
        if isinstance(image, NoImage):
            continue
        spec = packs[product.category].field(job.field)
        claim = Claim(value=Decimal(0), unit=spec.unit, source="image", quote=longest.text)
        transcribe = transcription_messages(roles.transcriber.prompt, image)
        judge = image_critic_messages(roles.image_critic.prompt, spec, claim, product, image)
        text_judge = critic_messages(roles.critic.prompt, spec, claim, product)
        first = fixer_messages(roles.fixer.prompt, spec, product, longest)
        tokens += _vision_tokens(transcribe, 0, image_tokens)
        tokens += _CRITIC_CALLS * _vision_tokens(judge, verdict_chars, image_tokens)
        if vision_price is None or fixer_price is None or critic_price is None:
            continue  # An unpriced model: the cost can't be bounded, only the tokens.
        total += _most(transcribe, 0, vision_price, image_tokens)
        total += _most(first, answer_chars, fixer_price, None)
        total += _most((*first, *first), answer_chars, fixer_price, None)
        critic_call = max(
            _most(judge, verdict_chars, vision_price, image_tokens),
            _most(text_judge, verdict_chars, critic_price, None),
        )
        total += _CRITIC_CALLS * critic_call
    if unpriced is not None:
        return _ImageBound(f"not known: {_model(unpriced)} has no price", tokens)
    rounded = total.quantize(Decimal("0.0001"), ROUND_CEILING)
    return _ImageBound(f"at most ${decimal_text(rounded)} at today's prices", tokens)


def _vision_tokens(messages: tuple[BaseMessage, ...], chars: int, image_tokens: int | None) -> int:
    estimate = estimated_input_tokens(messages, tools_chars=chars, image_tokens=image_tokens)
    return estimate + MAX_OUTPUT_TOKENS


def _most(
    messages: tuple[BaseMessage, ...], chars: int, price: ModelPrice, image_tokens: int | None
) -> Decimal:
    return most_call_cost(
        messages,
        tools_chars=chars,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        price=price,
        image_tokens=image_tokens,
    )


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


def _image_header(header: list[str], text_results: Path, roles: ImageRoles) -> list[str]:
    """The text pass's header, named as an image run, with the vision model and its prompts."""
    first, *rest = header
    vision = (
        f"Vision:  {_model(roles.transcriber)}, prompts {roles.transcriber.prompt.id}, "
        f"{roles.image_critic.prompt.id}"
    )
    fixer, critic, caps = rest
    return [
        f"Image {first[0].lower()}{first[1:]}",
        f"Text results: {text_results}",
        vision,
        fixer,
        f"{critic}, for claims from the listing's text",
        caps,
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

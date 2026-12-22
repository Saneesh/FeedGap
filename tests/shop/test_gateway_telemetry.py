"""What the gateway adds to a run's logs and spans: retries, waits, cache hits and budget stops."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from groq import RateLimitError
from langchain_core.messages import AIMessage
from openinference.semconv.trace import SpanAttributes
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.gateway.budget import RunBudget
from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.gateway import Gateway
from feedgap.gateway.rate_limit import RateLimiter
from feedgap.gateway.retry import RetryPolicy
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import Outcome, RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.logs import log_to_file
from feedgap.telemetry.spans import SpanTelemetry


class Clock:
    """A clock that only moves when something sleeps, so nothing really waits."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def rate_limited() -> RateLimitError:
    """A 429 as the Groq SDK raises it."""
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(429, request=request)
    return RateLimitError("Too many requests", response=response, body=None)


def run(
    model: ScriptedChatModel, view: FeedView, log: Path, gateway: Gateway, prices: Any = PRICES
) -> tuple[RunRecord, list[ReadableSpan]]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    with log_to_file(log, "info"):
        record = run_shopper(
            model,
            MODEL,
            PROMPT,
            MISSION,
            view,
            prices=prices,
            clock=fake_clock(),
            timer=fake_timer(),
            code_version=lambda: "0.1.0",
            telemetry=SpanTelemetry(provider.get_tracer("feedgap")),
            gateway=gateway,
        )
    spans = sorted(exporter.get_finished_spans(), key=lambda span: span.start_time or 0)
    return record, spans


def lines(log: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def model_call_metadata(spans: list[ReadableSpan]) -> list[dict[str, Any]]:
    return [
        json.loads(str((span.attributes or {})[SpanAttributes.METADATA]))
        for span in spans
        if span.name == "model_call"
    ]


def test_a_wait_and_a_retry_are_logged_before_the_reply(view: FeedView, tmp_path: Path) -> None:
    clock = Clock()
    limiter = RateLimiter(rpm=2, tpm=10**9, clock=clock, sleep=clock.sleep)
    # Two requests at 0 s fill the window; at 58 s the next one waits 2 s for them to expire.
    limiter.acquire(1)
    limiter.acquire(1)
    clock.now = 58.0
    gateway = Gateway(
        retry=RetryPolicy(retries=3),
        limiter=limiter,
        sleep=clock.sleep,
        random=lambda: 0.0,
    )
    model = ScriptedChatModel(replies=[rate_limited(), tool_reply(PICK)])
    log = tmp_path / "feedgap.log.jsonl"

    run(model, view, log, gateway)

    events = lines(log)
    names = [line["event"] for line in events]
    assert names[:4] == [
        "run_started",
        "rate_limit_waited",
        "model_call_retried",
        "model_call_finished",
    ]
    waited, retried = events[1], events[2]
    assert waited["wait_seconds"] == 2.0
    assert waited["step"] == 1
    assert retried["attempt"] == 1
    assert "RateLimitError" in retried["error"]
    assert retried["wait_seconds"] == 1.0
    assert {line["run_id"] for line in events} == {events[0]["run_id"]}


def test_a_retried_call_span_has_its_attempts_and_wait(view: FeedView, tmp_path: Path) -> None:
    clock = Clock()
    # Three requests at 0 s fill the window, so the first attempt, at 58.5 s, waits 1.5 s. The
    # three attempts then fit in the window together, so only the first one waits.
    limiter = RateLimiter(rpm=3, tpm=10**9, clock=clock, sleep=clock.sleep)
    for _ in range(3):
        limiter.acquire(1)
    clock.now = 58.5
    gateway = Gateway(
        retry=RetryPolicy(retries=3), limiter=limiter, sleep=clock.sleep, random=lambda: 0.0
    )
    model = ScriptedChatModel(replies=[rate_limited(), rate_limited(), tool_reply(PICK)])

    _, spans = run(model, view, tmp_path / "log.jsonl", gateway)

    [metadata] = model_call_metadata(spans)
    assert metadata["attempts"] == 3
    assert metadata["rate_limit_wait_seconds"] == 1.5
    assert metadata["cached"] is False


def test_a_cache_hit_is_logged_and_its_span_says_cached(view: FeedView, tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path / "cache.sqlite")
    replies: list[AIMessage | Exception] = [
        tool_reply(SEARCH, input_tokens=900, output_tokens=40),
        tool_reply(PICK),
    ]
    run(ScriptedChatModel(replies=replies), view, tmp_path / "first.jsonl", Gateway(cache=cache))
    log = tmp_path / "second.jsonl"

    # The same run again: its first call is the same call, so the cache answers it.
    _, spans = run(ScriptedChatModel(replies=[]), view, log, Gateway(cache=cache))

    names = [line["event"] for line in lines(log)]
    assert names[1:3] == ["cache_hit", "model_call_finished"]
    first = model_call_metadata(spans)[0]
    assert first["cached"] is True
    assert first["attempts"] == 0
    first_span = next(span for span in spans if span.name == "model_call")
    assert (first_span.attributes or {})[SpanAttributes.LLM_COST_TOTAL] == 0.0


def test_a_budget_stop_is_logged_and_makes_no_model_call_span(
    view: FeedView, tmp_path: Path
) -> None:
    price = ModelPrice(input=Decimal("0.05"), output=Decimal("0.20"))
    prices = PRICES.model_copy(update={"models": {"groq:test-model": price}})
    gateway = Gateway(budget=RunBudget(Decimal("0.0002")), max_output_tokens=100)
    model = ScriptedChatModel(
        replies=[tool_reply(SEARCH, input_tokens=1000, output_tokens=500), tool_reply(READ)]
    )
    log = tmp_path / "feedgap.log.jsonl"

    record, spans = run(model, view, log, gateway, prices)

    assert record.outcome is Outcome.BUDGET
    events = lines(log)
    names = [line["event"] for line in events]
    assert names == [
        "run_started",
        "model_call_finished",
        "tool_call_finished",
        "budget_reached",
        "run_finished",
    ]
    budget = events[3]
    assert budget["step"] == 2
    assert budget["cap"] == "0.0002"
    assert budget["spent"] == "0.00015"
    assert len([span for span in spans if span.name == "model_call"]) == 1
    [run_span] = [span for span in spans if span.name == "shopper_run"]
    run_metadata = json.loads(str((run_span.attributes or {})[SpanAttributes.METADATA]))
    assert run_metadata["outcome"] == "budget"

"""What the agent loop reports to its telemetry, checked with a fake that records each event."""

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.messages.tool import ToolCall
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer

from feedgap.config.model_ref import ModelRef
from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import Outcome, RunRecord, Step, ToolCallRecord, run_shopper
from feedgap.shop.missions import Mission
from feedgap.shop.run_context import RunContext
from feedgap.shop.view import FeedView

Event = tuple[Any, ...]


class RecordingToolCall:
    def __init__(self, events: list[Event]) -> None:
        self.events = events

    def finished(self, record: ToolCallRecord, *, is_error: bool) -> None:
        self.events.append(("tool_call_finished", record.name, is_error))


class RecordingModelCall:
    def __init__(self, events: list[Event]) -> None:
        self.events = events

    def waited(self, wait_seconds: float) -> None:
        self.events.append(("rate_limit_waited", wait_seconds))

    def retried(self, attempt: int, error: str, wait_seconds: float) -> None:
        self.events.append(("model_call_retried", attempt))

    def replied(self, reply: AIMessage, step: Step) -> None:
        self.events.append(("model_call_replied", step.input_tokens))

    def failed(self, error: str) -> None:
        self.events.append(("model_call_failed", error))

    @contextmanager
    def tool_call(self, call: ToolCall) -> Generator[RecordingToolCall]:
        self.events.append(("tool_call_started", call["name"]))
        yield RecordingToolCall(self.events)


class RecordingRun:
    trace_id = "trace-123"

    def __init__(self, events: list[Event]) -> None:
        self.events = events

    @contextmanager
    def model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> Generator[RecordingModelCall]:
        self.events.append(("model_call_started", step_number, len(messages)))
        yield RecordingModelCall(self.events)
        self.events.append(("model_call_ended", step_number))

    def budget_reached(
        self, step_number: int, spent: Decimal, cap: Decimal, most_next_call: Decimal
    ) -> None:
        self.events.append(("budget_reached", step_number))

    def finished(self, record: RunRecord) -> None:
        self.events.append(("run_finished", record.outcome))


class RecordingTelemetry:
    def __init__(self) -> None:
        self.events: list[Event] = []

    @contextmanager
    def run(
        self,
        run_id: str,
        mission: Mission,
        prompt: Prompt,
        model_ref: ModelRef,
        context: RunContext,
    ) -> Generator[RecordingRun]:
        self.events.append(("run_started", mission.id, prompt.id, model_ref.model_id))
        yield RecordingRun(self.events)
        self.events.append(("run_ended",))


def _run(model: ScriptedChatModel, view: FeedView, telemetry: RecordingTelemetry) -> RunRecord:
    return run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
        code_version=lambda: "0.1.0",
        telemetry=telemetry,
    )


def test_loop_reports_each_event_in_order(view: FeedView) -> None:
    telemetry = RecordingTelemetry()
    model = ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=300, output_tokens=10),
            tool_reply(READ, input_tokens=500, output_tokens=10),
            tool_reply(PICK, input_tokens=700, output_tokens=10),
        ]
    )

    _run(model, view, telemetry)

    assert telemetry.events == [
        ("run_started", "narrow-dishwasher", "shopper/v1", "test-model"),
        # The model call's span covers the call only; tool calls nest under it afterwards.
        ("model_call_started", 1, 2),
        ("model_call_replied", 300),
        ("model_call_ended", 1),
        ("tool_call_started", "search_products"),
        ("tool_call_finished", "search_products", False),
        ("model_call_started", 2, 4),
        ("model_call_replied", 500),
        ("model_call_ended", 2),
        ("tool_call_started", "get_product"),
        ("tool_call_finished", "get_product", False),
        ("model_call_started", 3, 6),
        ("model_call_replied", 700),
        ("model_call_ended", 3),
        ("tool_call_started", "submit_pick"),
        ("tool_call_finished", "submit_pick", False),
        ("run_finished", Outcome.PICKED),
        ("run_ended",),
    ]


def test_failed_model_call_is_reported_with_its_error(view: FeedView) -> None:
    telemetry = RecordingTelemetry()
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), RuntimeError("429 rate limit reached")])

    _run(model, view, telemetry)

    failed = [event for event in telemetry.events if event[0] == "model_call_failed"]
    assert failed == [("model_call_failed", "RuntimeError: 429 rate limit reached")]
    assert telemetry.events[-2:] == [("run_finished", Outcome.ERROR), ("run_ended",)]


def test_an_error_result_is_reported_as_one(view: FeedView) -> None:
    telemetry = RecordingTelemetry()
    bad_read = ("get_product", {"product_id": "DW-999"})
    model = ScriptedChatModel(replies=[tool_reply(bad_read), tool_reply(PICK)])

    _run(model, view, telemetry)

    finished = [event for event in telemetry.events if event[0] == "tool_call_finished"]
    assert finished[0] == ("tool_call_finished", "get_product", True)


def test_record_trace_id_comes_from_the_telemetry(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(PICK)])

    record = _run(model, view, RecordingTelemetry())

    assert record.trace_id == "trace-123"


def test_default_telemetry_leaves_the_run_as_before(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(PICK)])

    record = run_shopper(model, MODEL, PROMPT, MISSION, view, code_version=lambda: "0.1.0")

    assert record.trace_id is None
    assert record.outcome is Outcome.PICKED
    assert len(record.steps) == 2

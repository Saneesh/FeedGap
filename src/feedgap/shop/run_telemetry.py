"""What the agent loop reports while it runs, so traces and logs can be built from one source.

The loop calls these methods; it never imports OpenTelemetry or logging. Each `Protocol` below says
which methods an object needs, without a shared base class: any class with matching methods fits
(this is "structural typing", checked by pyright). `NoTelemetry`, the default, does nothing. The
OpenTelemetry version lives in `feedgap.telemetry`.

The order of calls for one run:

    with telemetry.run(...) as run:                   # the run starts
        with run.model_call(1, messages) as call:     # one model call
            call.waited(2.0)                          # any rate-limit waits and retries, as
            call.retried(1, error, 1.0)               #   the gateway meets them
            call.replied(reply, step)                 # or call.failed(error)
        with call.tool_call(tool_call) as tool:       # after the model call, nested under it
            tool.finished(record, is_error=False)
        ...
        run.budget_reached(3, spent, cap, most)       # a call refused for the budget: no span
        run.finished(record)                          # the run's record, before the run ends
"""

# Postponed annotations: the names imported under TYPE_CHECKING exist only for the type checker.
# `feedgap.shop.agent` imports this module, so importing it back at run time would be circular.
from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from decimal import Decimal

    from langchain_core.messages import AIMessage, BaseMessage
    from langchain_core.messages.tool import ToolCall

    from feedgap.config.model_ref import ModelRef
    from feedgap.prompts.loader import Prompt
    from feedgap.shop.agent import RunRecord, Step, ToolCallRecord
    from feedgap.shop.missions import Mission
    from feedgap.shop.run_context import RunContext


class ToolCallTelemetry(Protocol):
    """One tool call."""

    def finished(self, record: ToolCallRecord, *, is_error: bool) -> None:
        """The tool ran; `is_error` is True when its result is an error the model is sent back."""
        ...


class ModelCallTelemetry(Protocol):
    """One model call, and the tool calls its reply asked for.

    It is also the gateway's `CallObserver`: `waited` and `retried` are its methods.
    """

    def waited(self, wait_seconds: float) -> None:
        """An attempt waited this long for room in the shared rate limit."""
        ...

    def retried(self, attempt: int, error: str, wait_seconds: float) -> None:
        """Attempt `attempt` failed with `error`; the next is sent after `wait_seconds`."""
        ...

    def replied(self, reply: AIMessage, step: Step) -> None:
        """The model replied. `step` holds its tokens, cost and timing, without tool calls yet."""
        ...

    def failed(self, error: str) -> None:
        """The model call raised an error, which ends the run."""
        ...

    def tool_call(self, call: ToolCall) -> AbstractContextManager[ToolCallTelemetry]:
        """One tool call the reply asked for. Used after the model call's own block has ended."""
        ...


class RunTelemetry(Protocol):
    """One run."""

    @property
    def trace_id(self) -> str | None:
        """The ID of this run's trace, or None when there is no trace."""
        ...

    def model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> AbstractContextManager[ModelCallTelemetry]:
        """One model call, sent `messages`. The block covers the call only."""
        ...

    def budget_reached(
        self, step_number: int, spent: Decimal, cap: Decimal, most_next_call: Decimal
    ) -> None:
        """The gateway refused call `step_number`: it could take the run past its cap."""
        ...

    def finished(self, record: RunRecord) -> None:
        """The run's record, once it is complete."""
        ...


class Telemetry(Protocol):
    """Where the loop reports a run."""

    def run(
        self,
        run_id: str,
        mission: Mission,
        prompt: Prompt,
        model_ref: ModelRef,
        context: RunContext,
    ) -> AbstractContextManager[RunTelemetry]:
        """One run, from its start to its end. `context` goes on every event of the run."""
        ...


class _NoToolCall:
    def finished(self, record: ToolCallRecord, *, is_error: bool) -> None:
        pass


class _NoModelCall:
    def waited(self, wait_seconds: float) -> None:
        pass

    def retried(self, attempt: int, error: str, wait_seconds: float) -> None:
        pass

    def replied(self, reply: AIMessage, step: Step) -> None:
        pass

    def failed(self, error: str) -> None:
        pass

    def tool_call(self, call: ToolCall) -> AbstractContextManager[ToolCallTelemetry]:
        # `nullcontext(x)` is a context manager that does nothing and gives back `x`.
        return nullcontext(_NoToolCall())


class _NoRun:
    trace_id: str | None = None

    def model_call(
        self, step_number: int, messages: Sequence[BaseMessage]
    ) -> AbstractContextManager[ModelCallTelemetry]:
        return nullcontext(_NoModelCall())

    def budget_reached(
        self, step_number: int, spent: Decimal, cap: Decimal, most_next_call: Decimal
    ) -> None:
        pass

    def finished(self, record: RunRecord) -> None:
        pass


class NoTelemetry:
    """Reports nothing: a run behaves exactly as it does without telemetry."""

    def run(
        self,
        run_id: str,
        mission: Mission,
        prompt: Prompt,
        model_ref: ModelRef,
        context: RunContext,
    ) -> AbstractContextManager[RunTelemetry]:
        return nullcontext(_NoRun())

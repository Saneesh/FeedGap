"""The attributes on model call and tool spans, with the OpenInference names Phoenix reads."""

import json
from typing import Any

from openinference.semconv.trace import MessageAttributes, SpanAttributes, ToolCallAttributes
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, SEARCH, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.telemetry.spans import SpanTelemetry


def _spans(model: ScriptedChatModel, view: FeedView) -> tuple[RunRecord, list[ReadableSpan]]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        prices=PRICES,
        clock=fake_clock(),
        timer=fake_timer(),
        code_version=lambda: "0.1.0",
        telemetry=SpanTelemetry(provider.get_tracer("feedgap")),
    )
    spans = sorted(exporter.get_finished_spans(), key=lambda span: span.start_time or 0)
    return record, spans


def _named(spans: list[ReadableSpan], name: str) -> list[dict[str, Any]]:
    return [dict(span.attributes or {}) for span in spans if span.name == name]


def test_model_call_span_has_tokens_cost_model_and_prompt_version(view: FeedView) -> None:
    model = ScriptedChatModel(
        replies=[
            tool_reply(
                PICK,
                input_tokens=1200,
                output_tokens=60,
                reasoning_tokens=30,
                cache_read_tokens=1000,
                finish_reason="tool_calls",
            )
        ]
    )

    record, spans = _spans(model, view)

    attributes = _named(spans, "model_call")[0]
    assert attributes["llm.token_count.prompt"] == 1200
    assert attributes["llm.token_count.completion"] == 60
    assert attributes["llm.token_count.total"] == 1260
    assert attributes["llm.token_count.completion_details.reasoning"] == 30
    assert attributes["llm.token_count.prompt_details.cache_read"] == 1000
    assert record.steps[0].cost is not None
    assert attributes["llm.cost.total"] == float(record.steps[0].cost)
    assert attributes["llm.model_name"] == "test-model"
    assert attributes["llm.provider"] == "groq"
    assert attributes["llm.prompt_template.version"] == "shopper/v1"
    assert json.loads(attributes["metadata"]) == {
        "step": 1,
        "finish_reason": "tool_calls",
        "attempts": 1,
        "rate_limit_wait_seconds": 0,
        "cached": False,
    }


def test_values_not_reported_are_left_out(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(PICK, input_tokens=100, output_tokens=10)])

    _, spans = _spans(model, view)

    attributes = _named(spans, "model_call")[0]
    assert "llm.token_count.completion_details.reasoning" not in attributes
    assert "llm.token_count.prompt_details.cache_read" not in attributes
    assert json.loads(attributes["metadata"]) == {
        "step": 1,
        "attempts": 1,
        "rate_limit_wait_seconds": 0,
        "cached": False,
    }


def test_a_reply_without_usage_has_no_tokens_or_cost(view: FeedView) -> None:
    _, spans = _spans(ScriptedChatModel(replies=[tool_reply(PICK)]), view)

    attributes = _named(spans, "model_call")[0]
    assert not [name for name in attributes if name.startswith(("llm.token_count", "llm.cost"))]


def test_model_call_span_has_the_messages_sent_and_the_reply(view: FeedView) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(PICK)])

    _, spans = _spans(model, view)

    first, second = _named(spans, "model_call")
    assert first["llm.input_messages.0.message.role"] == "system"
    assert first["llm.input_messages.0.message.content"] == PROMPT.text
    assert first["llm.input_messages.1.message.role"] == "user"
    assert first["llm.input_messages.1.message.content"] == MISSION.request
    reply = "llm.output_messages.0.message"
    assert first[f"{reply}.role"] == "assistant"
    assert first[f"{reply}.tool_calls.0.tool_call.function.name"] == "search_products"
    assert json.loads(first[f"{reply}.tool_calls.0.tool_call.function.arguments"]) == SEARCH[1]
    # The second call is sent the first reply and the tool's result.
    assert second["llm.input_messages.2.message.role"] == "assistant"
    assert second["llm.input_messages.2.message.tool_calls.0.tool_call.id"] == "call-1"
    assert second["llm.input_messages.3.message.role"] == "tool"
    assert second["llm.input_messages.3.message.tool_call_id"] == "call-1"
    assert "products" in second["llm.input_messages.3.message.content"]


def test_tool_span_has_its_arguments_and_result(view: FeedView) -> None:
    record, spans = _spans(ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(PICK)]), view)

    attributes = _named(spans, "search_products")[0]
    assert attributes["tool.name"] == "search_products"
    assert json.loads(attributes["input.value"]) == SEARCH[1]
    assert attributes["output.value"] == record.steps[0].tool_calls[0].result


def test_rejected_pick_is_an_error_result(view: FeedView) -> None:
    missing = ("submit_pick", {"product_id": "DW-999", "confirmed": [], "reasons": "Guess."})
    model = ScriptedChatModel(replies=[tool_reply(missing), tool_reply(PICK)])

    _, spans = _spans(model, view)

    rejected = next(span for span in spans if span.name == "submit_pick")
    assert "error" in json.loads(str((rejected.attributes or {})["output.value"]))
    assert rejected.status.status_code is StatusCode.ERROR
    accepted = [span for span in spans if span.name == "submit_pick"][1]
    assert accepted.status.status_code is not StatusCode.ERROR


def test_attribute_names_are_the_openinference_constants() -> None:
    assert SpanAttributes.LLM_TOKEN_COUNT_PROMPT == "llm.token_count.prompt"
    assert SpanAttributes.LLM_TOKEN_COUNT_COMPLETION == "llm.token_count.completion"
    assert SpanAttributes.LLM_TOKEN_COUNT_TOTAL == "llm.token_count.total"
    assert (
        SpanAttributes.LLM_TOKEN_COUNT_COMPLETION_DETAILS_REASONING
        == "llm.token_count.completion_details.reasoning"
    )
    assert (
        SpanAttributes.LLM_TOKEN_COUNT_PROMPT_DETAILS_CACHE_READ
        == "llm.token_count.prompt_details.cache_read"
    )
    assert SpanAttributes.LLM_COST_TOTAL == "llm.cost.total"
    assert SpanAttributes.LLM_MODEL_NAME == "llm.model_name"
    assert SpanAttributes.LLM_PROVIDER == "llm.provider"
    assert SpanAttributes.LLM_PROMPT_TEMPLATE_VERSION == "llm.prompt_template.version"
    assert SpanAttributes.LLM_INPUT_MESSAGES == "llm.input_messages"
    assert SpanAttributes.LLM_OUTPUT_MESSAGES == "llm.output_messages"
    assert SpanAttributes.TOOL_NAME == "tool.name"
    assert MessageAttributes.MESSAGE_TOOL_CALLS == "message.tool_calls"
    assert MessageAttributes.MESSAGE_TOOL_CALL_ID == "message.tool_call_id"
    assert ToolCallAttributes.TOOL_CALL_FUNCTION_NAME == "tool_call.function.name"
    assert ToolCallAttributes.TOOL_CALL_FUNCTION_ARGUMENTS_JSON == "tool_call.function.arguments"
    assert ToolCallAttributes.TOOL_CALL_ID == "tool_call.id"

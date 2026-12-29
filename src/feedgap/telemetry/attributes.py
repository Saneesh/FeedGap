"""OpenInference span attributes for model calls and tool calls.

OpenTelemetry attributes are flat: a value is a string, number or bool, never a nested object. So
OpenInference writes a list of messages as numbered names, such as
`llm.input_messages.0.message.role` = "system". A value the provider didn't report is left out,
never written as 0, so Phoenix doesn't show tokens that weren't counted.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from openinference.semconv.trace import MessageAttributes, SpanAttributes, ToolCallAttributes
from opentelemetry.util.types import AttributeValue

from feedgap.models.images import as_block, has_images, image_reference, is_image_block
from feedgap.shop.agent import Step

Attributes = dict[str, AttributeValue]

# LangChain's message types, as OpenInference names the roles.
_ROLES = {"system": "system", "human": "user", "ai": "assistant", "tool": "tool"}


def messages_attributes(prefix: str, messages: Sequence[BaseMessage]) -> Attributes:
    """Each message under `prefix` (`llm.input_messages` or `llm.output_messages`), numbered."""
    attributes: Attributes = {}
    for index, message in enumerate(messages):
        attributes |= _message_attributes(f"{prefix}.{index}", message)
    return attributes


def _message_attributes(prefix: str, message: BaseMessage) -> Attributes:
    attributes: Attributes = {
        f"{prefix}.{MessageAttributes.MESSAGE_ROLE}": _ROLES.get(message.type, message.type),
        f"{prefix}.{MessageAttributes.MESSAGE_CONTENT}": _content_text(message),
    }
    if isinstance(message, AIMessage):
        for index, call in enumerate(message.tool_calls):
            attributes |= _tool_call_attributes(
                f"{prefix}.{MessageAttributes.MESSAGE_TOOL_CALLS}.{index}", call
            )
    if isinstance(message, ToolMessage):
        attributes[f"{prefix}.{MessageAttributes.MESSAGE_TOOL_CALL_ID}"] = message.tool_call_id
    return attributes


def _content_text(message: BaseMessage) -> str:
    """The message's text, with each image written by reference (stage 8).

    A message with no image gives `message.text`, as before. In one with images, each text block
    and each image becomes a line, in order; an image's line names its path, size and SHA-256, so no
    base64 data reaches a span.
    """
    if not has_images(message) or isinstance(message.content, str):
        return message.text
    lines: list[str] = []
    for block in message.content:
        typed = as_block(block)
        if typed is None:
            lines.append(str(block))
        elif is_image_block(typed):
            lines.append(image_reference(typed))
        elif typed.get("type") == "text":
            lines.append(str(typed.get("text", "")))
    return "\n".join(lines)


def _tool_call_attributes(prefix: str, call: ToolCall) -> Attributes:
    attributes: Attributes = {
        f"{prefix}.{ToolCallAttributes.TOOL_CALL_FUNCTION_NAME}": call["name"],
        f"{prefix}.{ToolCallAttributes.TOOL_CALL_FUNCTION_ARGUMENTS_JSON}": to_json(call["args"]),
    }
    if call["id"]:
        attributes[f"{prefix}.{ToolCallAttributes.TOOL_CALL_ID}"] = call["id"]
    return attributes


def step_attributes(step_number: int, step: Step) -> Attributes:
    """Tokens, cost and the finish reason of one model call."""
    counts: Mapping[str, int | None] = {
        SpanAttributes.LLM_TOKEN_COUNT_PROMPT: step.input_tokens,
        SpanAttributes.LLM_TOKEN_COUNT_COMPLETION: step.output_tokens,
        SpanAttributes.LLM_TOKEN_COUNT_TOTAL: _total(step),
        SpanAttributes.LLM_TOKEN_COUNT_COMPLETION_DETAILS_REASONING: step.reasoning_tokens,
        SpanAttributes.LLM_TOKEN_COUNT_PROMPT_DETAILS_CACHE_READ: step.cache_read_tokens,
    }
    attributes: Attributes = {name: value for name, value in counts.items() if value is not None}
    if step.cost is not None:
        # Attributes can't hold a Decimal. A float is exact enough for display in Phoenix; the
        # exact cost stays in the run record.
        attributes[SpanAttributes.LLM_COST_TOTAL] = float(step.cost)
    # What the gateway did for the call: 0 attempts and cached when the cache answered it.
    metadata: dict[str, Any] = {
        "step": step_number,
        "attempts": step.attempts,
        "rate_limit_wait_seconds": step.rate_limit_wait_seconds,
        "cached": step.cached,
    }
    if step.finish_reason is not None:
        metadata["finish_reason"] = step.finish_reason
    attributes[SpanAttributes.METADATA] = to_json(metadata)
    return attributes


def _total(step: Step) -> int | None:
    if step.input_tokens is None or step.output_tokens is None:
        return None
    return step.input_tokens + step.output_tokens


def to_json(value: Any) -> str:
    """JSON text for an attribute; values JSON can't hold (a Decimal, say) become strings."""
    return json.dumps(value, ensure_ascii=False, default=str)

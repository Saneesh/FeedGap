"""Tests for how an image in a message is written to a span (stage 8).

A span records an image by reference: its path, its size in bytes and its SHA-256. The base64 data
(about 41,000 characters for a 30 KB spec image) never goes into a span, so Phoenix stays readable
and a trace is no copy of the image. The SHA-256 still ties the span to the exact image read.
"""

import base64
import hashlib
from collections.abc import Mapping

from langchain_core.messages import HumanMessage, SystemMessage
from openinference.semconv.trace import SpanAttributes
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from feedgap.telemetry.attributes import messages_attributes

IMAGE = b"\x89PNG fake image bytes" * 100
DATA = base64.b64encode(IMAGE).decode("ascii")
SHA = hashlib.sha256(IMAGE).hexdigest()
PREFIX = SpanAttributes.LLM_INPUT_MESSAGES


def _standard_block(path: str | None = "images/DW-010.png") -> dict[str, object]:
    block: dict[str, object] = {"type": "image", "base64": DATA, "mime_type": "image/png"}
    if path is not None:
        block["extras"] = {"path": path}
    return block


def _content(attributes: Mapping[str, object], index: int) -> object:
    return attributes[f"{PREFIX}.{index}.message.content"]


def test_an_image_block_is_written_as_its_path_size_and_sha256() -> None:
    message = HumanMessage([{"type": "text", "text": "Copy the text."}, _standard_block()])

    attributes = messages_attributes(PREFIX, [message])

    assert _content(attributes, 0) == (
        f"Copy the text.\n[image images/DW-010.png, {len(IMAGE)} bytes, sha256 {SHA}]"
    )


def test_an_image_url_block_is_written_the_same_way_without_a_path() -> None:
    block = {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{DATA}"}}

    attributes = messages_attributes(PREFIX, [HumanMessage([block])])

    assert _content(attributes, 0) == f"[image (no path), {len(IMAGE)} bytes, sha256 {SHA}]"


def test_text_messages_are_recorded_as_before() -> None:
    messages = [SystemMessage("You are a careful shopper."), HumanMessage("A 45 cm dishwasher.")]

    attributes = messages_attributes(PREFIX, messages)

    assert _content(attributes, 0) == "You are a careful shopper."
    assert _content(attributes, 1) == "A 45 cm dishwasher."
    assert attributes[f"{PREFIX}.1.message.role"] == "user"


def test_no_span_attribute_holds_the_base64_data() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    message = HumanMessage([{"type": "text", "text": "Copy the text."}, _standard_block()])

    with tracer.start_as_current_span("transcription") as span:
        span.set_attributes(messages_attributes(PREFIX, [message]))

    (finished,) = exporter.get_finished_spans()
    values = [str(value) for value in (finished.attributes or {}).values()]
    assert values
    assert not any(DATA[:200] in value for value in values)
    assert any(SHA in value for value in values)
    assert any("images/DW-010.png" in value for value in values)


def test_a_standard_block_with_a_data_url_is_written_the_same_way() -> None:
    # The form `fix/vision.py` sends: a standard image block whose `url` is a data URL.
    block = {
        "type": "image",
        "url": f"data:image/png;base64,{DATA}",
        "mime_type": "image/png",
        "extras": {"path": "images/DW-010.png"},
    }

    attributes = messages_attributes(PREFIX, [HumanMessage([block])])

    assert _content(attributes, 0) == (
        f"[image images/DW-010.png, {len(IMAGE)} bytes, sha256 {SHA}]"
    )

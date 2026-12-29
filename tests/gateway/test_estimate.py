"""Tests for the pre-call estimate of a call's tokens."""

import base64
import json

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    messages_to_dict,
)

from feedgap.gateway.estimate import estimated_input_tokens


def test_input_is_one_token_per_three_characters_of_messages_and_tools_rounded_up() -> None:
    messages = [SystemMessage("s" * 300), HumanMessage("h" * 30)]
    chars = len(json.dumps(messages_to_dict(messages), ensure_ascii=False))

    assert estimated_input_tokens(messages, tools_chars=100) == -(-(chars + 100) // 3)


def test_the_estimate_is_more_than_the_text_alone_would_suggest() -> None:
    # English averages about four characters a token, so one in three is on the safe side.
    text = "I need a dishwasher no wider than 45 cm. " * 20

    assert estimated_input_tokens([HumanMessage(text)], tools_chars=0) > len(text) / 4


# Images (stage 8). A provider counts an image as a fixed number of tokens, not by the length of its
# base64 data, so each image block is estimated at the model's `image_tokens`. A call with no image
# must estimate exactly as before, because the stage 6 sweep still resumes on this code.


def _shopper_call() -> list[BaseMessage]:
    return [
        SystemMessage(
            "You are a careful shopper. Use the tools to find a product that meets every "
            "requirement, then submit your pick."
        ),
        HumanMessage("I need a freestanding dishwasher no wider than 45 cm, under 49 dB."),
        AIMessage(
            "",
            tool_calls=[
                {
                    "name": "search_products",
                    "args": {
                        "category": "dishwasher",
                        "filters": [{"field": "width", "op": "<=", "value": 45, "unit": "cm"}],
                    },
                    "id": "call_1",
                }
            ],
        ),
        ToolMessage(
            '[{"id": "DW-010", "title": "Quiet 45 cm dishwasher", "width": "44.8 cm"}]',
            tool_call_id="call_1",
        ),
    ]


def _image_block(data_bytes: int) -> dict[str, object]:
    # base64 turns every 3 bytes into 4 characters, so a 30 KB PNG is about 41,000 characters.
    data = base64.b64encode(b"\x89" * data_bytes).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def test_a_text_only_shopper_call_estimates_as_it_did_before_images_were_counted() -> None:
    # 1219 was recorded with the stage 7 code, before this change.
    assert estimated_input_tokens(_shopper_call(), tools_chars=2400) == 1219
    assert estimated_input_tokens(_shopper_call(), tools_chars=2400, image_tokens=2048) == 1219


def test_an_image_counts_as_the_models_image_tokens_plus_the_rest_by_characters() -> None:
    prompt = "Copy the text of this image as written, one line per table row."
    with_image = [HumanMessage([{"type": "text", "text": prompt}, _image_block(30_000)])]
    text_only = [HumanMessage([{"type": "text", "text": prompt}])]

    estimate = estimated_input_tokens(with_image, tools_chars=0, image_tokens=2048)

    assert estimate == 2048 + estimated_input_tokens(text_only, tools_chars=0)


def test_a_30_kb_image_estimates_near_2100_tokens_not_13700() -> None:
    prompt = "Copy the text of this image as written, one line per table row."
    messages = [HumanMessage([{"type": "text", "text": prompt}, _image_block(30_000)])]

    estimate = estimated_input_tokens(messages, tools_chars=0, image_tokens=2048)

    assert 2048 < estimate < 2200
    # Below the free tier's 8,000 tokens a minute, so the rate limiter can run it with others.
    assert estimate < 8000


def test_each_image_counts_once() -> None:
    messages = [HumanMessage([_image_block(100), _image_block(100)])]

    assert estimated_input_tokens(messages, tools_chars=0, image_tokens=2048) >= 2 * 2048
    assert estimated_input_tokens(messages, tools_chars=0, image_tokens=2048) < 2 * 2048 + 100


def test_a_standard_langchain_image_block_counts_the_same_way() -> None:
    data = base64.b64encode(b"\x89" * 30_000).decode("ascii")
    block = {"type": "image", "base64": data, "mime_type": "image/png"}

    estimate = estimated_input_tokens([HumanMessage([block])], tools_chars=0, image_tokens=2048)

    assert estimate == 2048 + estimated_input_tokens([HumanMessage([])], tools_chars=0)


def test_without_image_tokens_an_image_counts_by_characters_as_before() -> None:
    # A model the capabilities file doesn't list as reading images gets no image count, so the
    # estimate stays the old, safe one (and the vision role refuses such a model anyway).
    messages = [HumanMessage([_image_block(30_000)])]

    assert estimated_input_tokens(messages, tools_chars=0) > 13_000

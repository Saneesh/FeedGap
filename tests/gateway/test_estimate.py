"""Tests for the pre-call estimate of a call's tokens."""

import json

from langchain_core.messages import HumanMessage, SystemMessage, messages_to_dict

from feedgap.gateway.estimate import estimated_input_tokens


def test_input_is_one_token_per_three_characters_of_messages_and_tools_rounded_up() -> None:
    messages = [SystemMessage("s" * 300), HumanMessage("h" * 30)]
    chars = len(json.dumps(messages_to_dict(messages), ensure_ascii=False))

    assert estimated_input_tokens(messages, tools_chars=100) == -(-(chars + 100) // 3)


def test_the_estimate_is_more_than_the_text_alone_would_suggest() -> None:
    # English averages about four characters a token, so one in three is on the safe side.
    text = "I need a dishwasher no wider than 45 cm. " * 20

    assert estimated_input_tokens([HumanMessage(text)], tools_chars=0) > len(text) / 4

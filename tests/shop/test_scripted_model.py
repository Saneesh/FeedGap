"""Tests for the scripted fake chat model used by the agent loop tests."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from scripted_model import ScriptedChatModel, ScriptExhaustedError, tool_reply


def test_returns_prepared_replies_in_order() -> None:
    model = ScriptedChatModel(replies=[AIMessage(content="one"), AIMessage(content="two")])

    assert model.invoke("hi").content == "one"
    assert model.invoke("again").content == "two"


def test_records_each_list_of_messages_it_receives() -> None:
    model = ScriptedChatModel(replies=[AIMessage(content="ok")])

    model.invoke([HumanMessage(content="find a dishwasher")])

    assert [[message.content for message in call] for call in model.received] == [
        ["find a dishwasher"]
    ]


def test_bind_tools_returns_the_same_model() -> None:
    model = ScriptedChatModel(replies=[])

    assert model.bind_tools([]) is model


def test_fails_clearly_when_it_runs_out_of_replies() -> None:
    model = ScriptedChatModel(replies=[AIMessage(content="only")])
    model.invoke("first")

    with pytest.raises(ScriptExhaustedError, match="1 prepared repl"):
        model.invoke("second")


def test_a_prepared_exception_is_raised() -> None:
    model = ScriptedChatModel(replies=[RuntimeError("rate limited")])

    with pytest.raises(RuntimeError, match="rate limited"):
        model.invoke("hi")


def test_tool_reply_builds_tool_calls_with_ids_and_usage() -> None:
    reply = tool_reply(("get_product", {"product_id": "DW-001"}), input_tokens=50, output_tokens=7)

    assert reply.tool_calls == [
        {
            "name": "get_product",
            "args": {"product_id": "DW-001"},
            "id": "call-1",
            "type": "tool_call",
        }
    ]
    assert reply.usage_metadata == {"input_tokens": 50, "output_tokens": 7, "total_tokens": 57}

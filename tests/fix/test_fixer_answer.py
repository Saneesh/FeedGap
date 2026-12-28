from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage

from feedgap.fix.claim import Claim, NotFound
from feedgap.fix.fixer import SubmitAnswer, Unreadable, parse_answer


def reply(*calls: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "submit_answer", "args": args, "id": f"call-{n}"}
            for n, args in enumerate(calls)
        ],
    )


FOUND = {
    "found": True,
    "value": "59.5",
    "unit": "cm",
    "source": "description",
    "quote": "Width 59.5 cm",
}


def test_the_tool_needs_only_found_and_lists_every_argument() -> None:
    schema = SubmitAnswer.model_json_schema()

    assert schema["required"] == ["found"]
    assert set(schema["properties"]) == {"found", "value", "unit", "source", "quote", "reason"}


def test_a_found_answer_is_a_claim() -> None:
    assert parse_answer(reply(FOUND)) == Claim(
        value=Decimal("59.5"), unit="cm", source="description", quote="Width 59.5 cm"
    )


def test_a_json_number_value_is_read_exactly() -> None:
    answer = parse_answer(reply(FOUND | {"value": 59.5}))

    assert isinstance(answer, Claim)
    assert answer.value == Decimal("59.5")


def test_a_not_found_answer() -> None:
    answer = parse_answer(reply({"found": False, "reason": "No width is stated."}))

    assert answer == NotFound(reason="No width is stated.")


def test_a_found_answer_missing_a_part_is_unreadable_naming_it() -> None:
    args = {key: value for key, value in FOUND.items() if key != "quote"}

    assert parse_answer(reply(args)) == Unreadable(
        reason="Invalid submit_answer arguments: a found answer needs a quote."
    )


def test_a_value_that_isnt_a_number_is_unreadable_with_pydantics_message() -> None:
    answer = parse_answer(reply(FOUND | {"value": "wide"}))

    assert isinstance(answer, Unreadable)
    assert answer.reason.startswith("Invalid submit_answer arguments: value: ")
    assert "decimal" in answer.reason


def test_a_not_found_answer_without_a_reason_is_unreadable() -> None:
    assert parse_answer(reply({"found": False})) == Unreadable(
        reason="Invalid submit_answer arguments: a not found answer needs a reason."
    )


def test_a_reply_with_no_tool_call_is_unreadable() -> None:
    assert parse_answer(AIMessage(content="It is 60 cm.")) == Unreadable(
        reason="The answer has no submit_answer call."
    )


def test_two_calls_are_unreadable() -> None:
    assert parse_answer(reply(FOUND, FOUND)) == Unreadable(
        reason="Call submit_answer once, not 2 times."
    )

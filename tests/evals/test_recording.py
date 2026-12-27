"""The recordings file (task 7.1): each recorded call's cache key and reply, one JSON object per
line, sorted by key, refusing any value shaped like an API key."""

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from feedgap.evals.recording import (
    Recorded,
    RecordingError,
    read_recordings,
    write_recordings,
)

# Made of repeated letters, not a real key: only its shape matters.
KEY_SHAPED = "gsk_" + "a" * 52


def a_reply(content: str = "", **fields: object) -> AIMessage:
    return AIMessage(
        content=content,
        tool_calls=[
            {"name": "search_products", "args": {"category": "dishwasher"}, "id": "call_1"}
        ],
        usage_metadata={
            "input_tokens": 1200,
            "output_tokens": 80,
            "total_tokens": 1280,
            "output_token_details": {"reasoning": 30},
        },
        **fields,
    )


def test_a_recording_round_trips_content_tool_calls_and_token_usage(tmp_path: Path) -> None:
    path = tmp_path / "recordings.jsonl"
    reply = a_reply("Looking for a slim one.")

    count = write_recordings(path, [Recorded("k1", "run-1 call 1", reply)])

    assert count == 1
    back = read_recordings(path)["k1"]
    assert back.content == "Looking for a slim one."
    assert back.tool_calls == reply.tool_calls
    assert back.usage_metadata == reply.usage_metadata


def test_the_file_is_sorted_by_key_one_json_object_per_line(tmp_path: Path) -> None:
    path = tmp_path / "recordings.jsonl"

    write_recordings(
        path,
        [Recorded("b", "run-1 call 2", a_reply()), Recorded("a", "run-1 call 1", a_reply())],
    )

    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["key"] for line in lines] == ["a", "b"]
    assert json.loads(lines[0])["call"] == "run-1 call 1"


def test_the_same_key_twice_is_written_once(tmp_path: Path) -> None:
    path = tmp_path / "recordings.jsonl"

    count = write_recordings(
        path, [Recorded("a", "run-1 call 1", a_reply()), Recorded("a", "run-2 call 1", a_reply())]
    )

    assert count == 1
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


def test_a_key_shaped_value_is_refused_naming_the_call_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    path = tmp_path / "recordings.jsonl"
    path.write_text("old\n", encoding="utf-8")

    with pytest.raises(RecordingError) as error:
        write_recordings(
            path,
            [
                Recorded("a", "run-1 call 1", a_reply()),
                Recorded("b", "run-2 call 3", a_reply(f"my key is {KEY_SHAPED}")),
            ],
        )

    assert "run-2 call 3" in str(error.value)
    # The key itself is never repeated in the message.
    assert KEY_SHAPED not in str(error.value)
    assert path.read_text(encoding="utf-8") == "old\n"


def test_a_key_hidden_in_metadata_is_refused_too(tmp_path: Path) -> None:
    reply = a_reply(response_metadata={"headers": {"authorization": f"Bearer {KEY_SHAPED}"}})

    with pytest.raises(RecordingError, match="run-1 call 1"):
        write_recordings(tmp_path / "r.jsonl", [Recorded("a", "run-1 call 1", reply)])

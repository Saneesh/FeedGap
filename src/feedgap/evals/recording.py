"""The recordings file: the chosen setup's model replies, kept in the repository for CI to replay.

Each line is one model call: its cache key (the hash of everything the model reads, see
`gateway/cache.py`), a label naming the run and call, and the reply as LangChain writes it with
`message_to_dict`, tool calls and token usage included. Lines are sorted by key, so a re-recording
diffs cleanly in review.

The file is committed, so it must never hold a secret. The replies come from the provider, not
from FeedGap's settings, but a check refuses anything shaped like an API key before writing.
"""

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from langchain_core.messages import AIMessage, message_to_dict, messages_from_dict

# Shapes of API keys: Groq's `gsk_...`, and the `sk-...` of OpenAI, Anthropic and others.
_KEY_SHAPES = re.compile(r"gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}")


class RecordingError(Exception):
    """The recordings can't be written or read."""


@dataclass(frozen=True)
class Recorded:
    """One recorded call: its cache key, a label such as `run-1 call 2`, and the reply."""

    key: str
    call: str
    reply: AIMessage


def recordings_path() -> Path:
    """Where the recordings live, inside the package beside the chosen setup file."""
    return Path(str(files("feedgap.evals") / "data" / "recordings.jsonl"))


def write_recordings(path: Path, recorded: Iterable[Recorded]) -> int:
    """Write the recordings to `path`, sorted by key, and return how many calls it holds.

    A key recorded twice is written once: the same key means the model read the same thing. Every
    line is checked before any is written, so a refused recording leaves the old file as it was.
    """
    by_key: dict[str, Recorded] = {}
    for item in recorded:
        by_key.setdefault(item.key, item)
    lines = [_line(by_key[key]) for key in sorted(by_key)]
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the file, then moved over it in one step: a crash mid-write can't leave half
    # a file. `os.replace` is atomic on one disk.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    os.replace(temporary, path)
    return len(lines)


def _line(item: Recorded) -> str:
    line = json.dumps(
        {"key": item.key, "call": item.call, "reply": message_to_dict(item.reply)},
        sort_keys=True,
        ensure_ascii=False,
    )
    if _KEY_SHAPES.search(line):
        # The value itself is never printed: the message names only where it is.
        raise RecordingError(
            f"The reply to {item.call} holds a value shaped like an API key, so nothing was "
            "written. Check where it came from before recording again."
        )
    return line


def read_recordings(path: Path) -> Mapping[str, AIMessage]:
    """The recorded replies in `path`, by cache key."""
    replies: dict[str, AIMessage] = {}
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            raw = json.loads(text)
            (message,) = messages_from_dict([raw["reply"]])
        except (ValueError, KeyError, TypeError) as error:
            raise RecordingError(f"{path} line {number} is not a recording: {error}") from None
        if not isinstance(message, AIMessage):
            raise RecordingError(f"{path} line {number} is not a model reply.")
        replies[raw["key"]] = message
    return replies

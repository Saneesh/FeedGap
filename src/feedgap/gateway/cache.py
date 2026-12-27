"""The response cache: a reply already received for the same call, read back instead of paid for.

Two calls are the same call when they send the same model the same messages, tools and settings,
in the same repeat of a batch. The repeat is part of the key on purpose: temperature 0 is not fully
deterministic on Groq, and measuring that variation is what repeats are for, so each repeat gets
its own replies. Within a repeat, a batch that is resumed or run again costs nothing for the calls
it has already made.

Replies are kept in a SQLite file (`sqlite3` is Python's built-in driver for SQLite, a database in
a single file). Each call opens its own connection, so runs in parallel threads can share the file;
SQLite takes care of the locking.
"""

import hashlib
import json
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    ToolMessage,
    message_to_dict,
    messages_from_dict,
)

from feedgap.gateway.context import CallContext

_SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    key TEXT PRIMARY KEY,
    reply TEXT NOT NULL
)
"""

# How long a connection waits for another thread's write to finish before giving up, in seconds.
_LOCK_TIMEOUT_SECONDS = 30.0


class ResponseCache:
    """Replies by call key, in the SQLite file at `path` (created with its folder when missing)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection, connection:
            connection.execute(_SCHEMA)

    def get(self, key: str) -> AIMessage | None:
        """The stored reply for `key`, or None."""
        with self._connect() as connection:
            row = connection.execute("SELECT reply FROM responses WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        # `messages_from_dict` is langchain-core's way back from `message_to_dict`: it rebuilds
        # the reply with its tool calls and token usage.
        (message,) = messages_from_dict([json.loads(row[0])])
        return message if isinstance(message, AIMessage) else None

    def put(self, key: str, reply: AIMessage) -> None:
        """Store `reply` under `key`. A reply already stored under it is kept."""
        text = json.dumps(message_to_dict(reply), ensure_ascii=False)
        with self._connect() as connection, connection:
            connection.execute("INSERT OR IGNORE INTO responses VALUES (?, ?)", (key, text))

    def _connect(self) -> closing[sqlite3.Connection]:
        # `closing` closes the connection when the `with` block ends.
        return closing(sqlite3.connect(self.path, timeout=_LOCK_TIMEOUT_SECONDS))


def cache_key(
    messages: Sequence[BaseMessage], context: CallContext, call_settings: Mapping[str, Any]
) -> str:
    """The SHA-256 of everything that makes a call the call it is, as 64 hex characters."""
    parts = {
        "provider": context.model.provider,
        "model": context.model.model_id,
        # The effort sits with the call settings. An unset one is hashed as null, so it never
        # matches a set one.
        "settings": {**call_settings, "reasoning_effort": context.reasoning_effort},
        "tools": context.tools_fingerprint,
        "repeat": context.run.repeat,
        "messages": [_what_the_model_reads(message) for message in messages],
    }
    # `sort_keys` and fixed separators make the same parts give the same text every time.
    text = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _what_the_model_reads(message: BaseMessage) -> dict[str, Any]:
    """A message as the model receives it: its type, content, tool calls and the call a tool
    result answers. IDs and provider metadata are left out: they differ on every reply, so with
    them no two runs would ever share a key."""
    read: dict[str, Any] = {"type": message.type, "content": message.content}
    if isinstance(message, AIMessage):
        read["tool_calls"] = [
            {"name": call["name"], "args": call["args"], "id": call["id"]}
            for call in message.tool_calls
        ]
    if isinstance(message, ToolMessage):
        read["tool_call_id"] = message.tool_call_id
    return read

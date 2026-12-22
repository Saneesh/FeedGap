"""Fingerprints of what the model was given: the prompt text and the tool descriptions.

A prompt ID such as `shopper/v1` relies on a rule (never edit a version in place). The fingerprint
checks that rule: two runs with the same ID but different text get different fingerprints. Tool
descriptions have no version of their own, so their fingerprint is the only marker of a change.
"""

import hashlib
import json
from collections.abc import Sequence

from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool


def prompt_fingerprint(text: str) -> str:
    """The SHA-256 of the prompt text, as 64 hex characters."""
    return _sha256(text)


def tools_fingerprint(tools: Sequence[BaseTool]) -> str:
    """The SHA-256 of the tools' JSON schemas, in the form and order the model receives them."""
    return _sha256(_tool_schemas_text(tools))


def tools_chars(tools: Sequence[BaseTool]) -> int:
    """The length of the tools' JSON schemas: part of every call's input, for its token estimate."""
    return len(_tool_schemas_text(tools))


def _tool_schemas_text(tools: Sequence[BaseTool]) -> str:
    # `convert_to_openai_tool` is what the chat model's `bind_tools` sends for each tool: name,
    # description and argument schema. `sort_keys` makes the JSON text the same on every run.
    schemas = [convert_to_openai_tool(tool) for tool in tools]
    return json.dumps(schemas, sort_keys=True, ensure_ascii=False)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

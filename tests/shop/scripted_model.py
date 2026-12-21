"""A fake chat model that replies from a script, so agent tests never call a real model.

langchain-core's own fake chat models don't support `bind_tools`, which the agent loop needs. This
one subclasses `BaseChatModel`, the interface every LangChain chat model implements, so the loop
can't tell it from `ChatGroq`.
"""

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict, Field, SkipValidation


class ScriptExhaustedError(AssertionError):
    """The code under test called the model more times than the script has replies."""


class ScriptedChatModel(BaseChatModel):
    """Returns `replies` in order, one per call; an exception in the list is raised instead."""

    # `arbitrary_types_allowed` lets pydantic hold exceptions; `SkipValidation` stops it trying to
    # turn an exception into an AIMessage.
    model_config = ConfigDict(arbitrary_types_allowed=True)

    replies: SkipValidation[list[AIMessage | Exception]]
    received: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":
        # A real model sends the tools' schemas to the provider; the script doesn't need them.
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        call = len(self.received)
        self.received.append(list(messages))
        if call >= len(self.replies):
            raise ScriptExhaustedError(
                f"Model called {call + 1} times, but the script has {len(self.replies)} prepared "
                "replies."
            )
        reply = self.replies[call]
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def tool_reply(
    *calls: tuple[str, dict[str, Any]],
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    cache_read_tokens: int | None = None,
    reply_id: str | None = None,
    finish_reason: str | None = None,
) -> AIMessage:
    """A reply asking for `calls`, each `(tool name, arguments)`, with optional usage and metadata.

    Usage, reply ID and finish reason are shaped the way langchain-groq reports them.
    """
    tool_calls = [
        {"name": name, "args": args, "id": f"call-{index}", "type": "tool_call"}
        for index, (name, args) in enumerate(calls, start=1)
    ]
    usage: dict[str, Any] | None = None
    if input_tokens is not None and output_tokens is not None:
        usage = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
        }
        if reasoning_tokens is not None:
            usage["output_token_details"] = {"reasoning": reasoning_tokens}
        if cache_read_tokens is not None:
            usage["input_token_details"] = {"cache_read": cache_read_tokens}
    metadata = {"finish_reason": finish_reason} if finish_reason else {}
    return AIMessage(
        content="",
        id=reply_id,
        tool_calls=tool_calls,
        usage_metadata=usage,
        response_metadata=metadata,
    )

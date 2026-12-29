"""The most a call could use, estimated before it is sent, for the rate limit and the budget.

Input tokens are estimated at one per three characters of the messages (as LangChain serialises
them) and the tool schemas. English text averages about four characters a token, so the estimate
errs high, which is the safe side for both a limit and a cap. A tokenizer would be exact, but there
is one per model family, and a safe estimate is all either check needs.

Images (stage 8) are the exception. A provider counts an image as a fixed number of tokens (2,048
on Groq's Qwen), while its base64 data is tens of thousands of characters: a 30 KB spec image would
estimate at about 13,700 tokens. So each image block counts as the model's `image_tokens` from the
capabilities file, and only the rest of the message is counted by characters. A message with no
image is serialised exactly as before, so text-only estimates don't change by a single token.
"""

import json
import math
from collections.abc import Mapping, Sequence
from functools import cache
from typing import cast

from langchain_core.messages import BaseMessage, messages_to_dict

from feedgap.config.model_ref import ModelRef
from feedgap.models.clients import CapabilitiesFile, load_capabilities

CHARS_PER_TOKEN = 3

# The content block types that hold an image: OpenAI's `image_url`, which FeedGap sends and Groq
# reads, and LangChain's standard `image` block, which langchain-groq converts to it.
IMAGE_BLOCK_TYPES = frozenset({"image_url", "image"})


def estimated_input_tokens(
    messages: Sequence[BaseMessage], *, tools_chars: int, image_tokens: int | None = None
) -> int:
    """The input tokens a call with `messages` and tool schemas of `tools_chars` may use.

    `image_tokens` is what one image counts as on the call's model, or None for a model that reads
    no images: then an image is counted by its characters, as any other text.
    """
    images = 0
    if image_tokens is not None:
        images = sum(_image_count(message) for message in messages)
        messages = [_without_images(message) for message in messages]
    # `messages_to_dict` is langchain-core's own serialisation of messages, tool calls included.
    text = json.dumps(messages_to_dict(messages), ensure_ascii=False)
    characters = math.ceil((len(text) + tools_chars) / CHARS_PER_TOKEN)
    return characters + images * (image_tokens or 0)


def image_tokens_for(model: ModelRef) -> int | None:
    """What one image counts as on `model`, by the shipped capabilities file."""
    return _shipped_capabilities().image_tokens_of(model)


# `@cache` keeps the first result, so the file is read once per process, not on every call.
@cache
def _shipped_capabilities() -> CapabilitiesFile:
    return load_capabilities()


def is_image_block(block: object) -> bool:
    """Whether a message content block holds an image."""
    if not isinstance(block, Mapping):
        return False
    # `cast` only tells the type checker what the block holds; it changes nothing at run time.
    # A content block is a JSON-like dict with string keys.
    return cast("Mapping[str, object]", block).get("type") in IMAGE_BLOCK_TYPES


def _image_count(message: BaseMessage) -> int:
    content = message.content
    if isinstance(content, str):
        return 0
    return sum(1 for block in content if is_image_block(block))


def _without_images(message: BaseMessage) -> BaseMessage:
    # A message with no image is returned as it is, so its serialisation can't change.
    content = message.content
    if isinstance(content, str) or not any(is_image_block(block) for block in content):
        return message
    kept = [block for block in content if not is_image_block(block)]
    # `model_copy(update=...)` returns a new message with that field replaced; the original stays.
    return message.model_copy(update={"content": kept})

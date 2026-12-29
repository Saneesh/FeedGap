"""Image content blocks in chat messages (stage 8): recognising them and describing them.

A message's content is either a string or a list of blocks, each a dict with a `type`. FeedGap
sends images as LangChain's standard `image` block (`base64` data, a `mime_type`, and the file's
path under `extras`); langchain-groq turns that into the `image_url` block with a data URL that
Groq reads, and drops `extras`, so the path never reaches the provider. The gateway's estimate and
the span attributes both need to find those blocks, so the code that does it lives here, once.
"""

import base64
import hashlib
from collections.abc import Mapping
from typing import cast

from langchain_core.messages import BaseMessage

# OpenAI's `image_url` block, which Groq reads, and LangChain's standard `image` block.
IMAGE_BLOCK_TYPES = frozenset({"image_url", "image"})


def as_block(block: object) -> Mapping[str, object] | None:
    """The block as a typed mapping, or None when it isn't a dict-like block."""
    if not isinstance(block, Mapping):
        return None
    # `cast` only tells the type checker what the block holds; it changes nothing at run time.
    # A content block is a JSON-like dict with string keys.
    return cast("Mapping[str, object]", block)


def is_image_block(block: object) -> bool:
    """Whether a message content block holds an image."""
    typed = as_block(block)
    return typed is not None and typed.get("type") in IMAGE_BLOCK_TYPES


def has_images(message: BaseMessage) -> bool:
    """Whether any block of the message's content is an image."""
    content = message.content
    return not isinstance(content, str) and any(is_image_block(block) for block in content)


def image_reference(block: Mapping[str, object]) -> str:
    """The image block as text: `[image <path>, <bytes> bytes, sha256 <hex>]`, never its data."""
    data = image_bytes(block)
    return f"[image {image_path(block) or '(no path)'}, {len(data)} bytes, sha256 {_sha256(data)}]"


def image_path(block: Mapping[str, object]) -> str | None:
    """The path FeedGap recorded in the block's `extras`, if any."""
    extras = as_block(block.get("extras"))
    path = extras.get("path") if extras else None
    return path if isinstance(path, str) else None


def image_bytes(block: Mapping[str, object]) -> bytes:
    """The image's bytes, decoded from the block's base64 data or its `data:` URL.

    The `base64` and `url` keys are LangChain's standard image block, `image_url` is OpenAI's.
    """
    encoded = block.get("base64")
    if isinstance(encoded, str):
        return base64.b64decode(encoded)
    # A standard block may hold a `url`; an `image_url` block holds it one level down.
    image_url = as_block(block.get("image_url"))
    url = image_url.get("url") if image_url else block.get("url")
    # A data URL is `data:<mime type>;base64,<data>`; everything after the first comma is data.
    return base64.b64decode(url.partition(",")[2]) if isinstance(url, str) else b""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

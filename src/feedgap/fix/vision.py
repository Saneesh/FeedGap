"""The image side of a fix job (stage 8): which image it reads, and turning that image into text.

A spec image often states values the listing's text leaves out. The Fixer could look at the image
itself, but then code could never check its quote, because code can't read an image. So the vision
model first copies the image's text into a transcript, and the stage 7 Fixer quotes that transcript
as it quotes the description; the evidence check then finds the quote in the transcript
(design.md, decision 1). A misread number would pass that check, so the image Critic reads the image
afresh (`critic.py`).

The transcription is shown the prompt and the image, nothing else: not the job's field, not the
listing's text, not the answer key. It can't bend its reading towards the answer a job wants, and
one transcript serves every field of the product (decision 2).

Libraries:
- `langchain-core`'s standard `image` content block carries the image as a base64 data URL. The
  Groq client turns it into the `image_url` block Groq reads and drops the block's `extras`, so the
  file's path rides along for the trace (`models/images.py`) without reaching the provider.
- `mimetypes` (standard library) names the image's type from its file name, such as `image/png`.
"""

import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from feedgap.catalog.product import Product
from feedgap.prompts.loader import Prompt

TRANSCRIBER_PROMPT_ID = "transcriber/v1"


@dataclass(frozen=True)
class SpecImage:
    """The image a job reads: its file, and its name as the feed lists it (for records)."""

    path: Path
    name: str


@dataclass(frozen=True)
class NoImage:
    """The product has no image to read, or its file is missing: the job ends `not_found`."""

    reason: str


@dataclass(frozen=True)
class Transcript:
    """The image's text, as the vision model copied it: one line per table row."""

    text: str


@dataclass(frozen=True)
class UnreadableImage:
    """The vision model replied with no text: the job ends `not_found`, with no Fixer call."""

    reason: str


def spec_image(product: Product, feed: Path) -> SpecImage | NoImage:
    """The product's first image, resolved against the feed file's folder.

    A feed lists images relative to itself (`images/DW-010.png` beside `feed.jsonl`), so the same
    feed works wherever its folder is copied. Only the first image is read (design.md, non-goals).
    """
    if not product.images:
        return NoImage(reason=f"Product {product.product_id} has no image.")
    name = product.images[0]
    path = feed.parent / name
    if not path.is_file():
        return NoImage(reason=f"The image {name} of product {product.product_id} doesn't exist.")
    return SpecImage(path=path, name=name)


def transcription_messages(prompt: Prompt, image: SpecImage) -> tuple[BaseMessage, ...]:
    """The prompt, then one message holding only the image.

    Nothing here depends on the job or the product, so two jobs on one image send the same
    messages, and the gateway's response cache answers the second (design.md, decision 10).
    """
    return (SystemMessage(content=prompt.text), HumanMessage(content=[image_block(image)]))


def image_block(image: SpecImage) -> dict[str, object]:
    """The image as a LangChain standard image block with a base64 data URL."""
    mime_type = mimetypes.guess_type(image.name)[0] or "image/png"
    encoded = base64.b64encode(image.path.read_bytes()).decode("ascii")
    return {
        "type": "image",
        "url": f"data:{mime_type};base64,{encoded}",
        "mime_type": mime_type,
        "extras": {"path": image.name},
    }


def parse_transcript(reply: AIMessage) -> Transcript | UnreadableImage:
    """The reply's text as the transcript; a reply with no text means the image couldn't be read."""
    text = reply.text.strip()
    if not text:
        return UnreadableImage(reason="The image couldn't be read: the transcription was empty.")
    return Transcript(text=text)

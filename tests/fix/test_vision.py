"""Tests for the image path of a fix job: which image it reads, and what the transcription sees.

The transcription is shown the prompt and the image, nothing else: not the job's field, not the
listing's text, not the answer key. A transcription that doesn't know what it is looking for can't
bend its reading towards an answer (image-reading spec, "What the transcription call is shown").
"""

import base64
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.messages.block_translators.openai import convert_to_openai_data_block

from feedgap.catalog.product import Attribute, Product
from feedgap.fix.vision import (
    TRANSCRIBER_PROMPT_ID,
    NoImage,
    SpecImage,
    Transcript,
    UnreadableImage,
    parse_transcript,
    spec_image,
    transcription_messages,
)
from feedgap.prompts.loader import load_prompt

PNG = b"\x89PNG\r\n\x1a\n fake spec image"


def _product(images: tuple[str, ...] = ("images/DW-010.png",)) -> Product:
    return Product(
        product_id="DW-010",
        category="dishwasher",
        title="Brightwell Prime Dishwasher",
        bullets=("Quiet: 42 dB",),
        description="A quiet dishwasher for 12 place settings.",
        attributes={"width": Attribute()},
        images=images,
    )


def _feed_with_image(tmp_path: Path) -> Path:
    feed = tmp_path / "generated" / "feed.jsonl"
    (feed.parent / "images").mkdir(parents=True)
    feed.write_text("", encoding="utf-8")
    (feed.parent / "images" / "DW-010.png").write_bytes(PNG)
    return feed


def test_the_image_is_the_first_image_resolved_against_the_feeds_folder(tmp_path: Path) -> None:
    feed = _feed_with_image(tmp_path)
    product = _product(("images/DW-010.png", "images/other.png"))

    image = spec_image(product, feed)

    assert image == SpecImage(path=feed.parent / "images" / "DW-010.png", name="images/DW-010.png")


def test_a_product_with_no_image_gives_a_reason(tmp_path: Path) -> None:
    image = spec_image(_product(()), _feed_with_image(tmp_path))

    assert isinstance(image, NoImage)
    assert "DW-010" in image.reason
    assert "no image" in image.reason


def test_a_missing_image_file_gives_a_reason_naming_it(tmp_path: Path) -> None:
    feed = tmp_path / "feed.jsonl"

    image = spec_image(_product(), feed)

    assert isinstance(image, NoImage)
    assert "images/DW-010.png" in image.reason


def test_the_messages_are_the_prompt_and_one_image_block(tmp_path: Path) -> None:
    feed = _feed_with_image(tmp_path)
    image = spec_image(_product(), feed)
    assert isinstance(image, SpecImage)
    prompt = load_prompt(TRANSCRIBER_PROMPT_ID)

    system, human = transcription_messages(prompt, image)

    assert isinstance(system, SystemMessage)
    assert system.content == prompt.text
    assert isinstance(human, HumanMessage)
    assert isinstance(human.content, list)
    (block,) = human.content
    assert isinstance(block, dict)
    # What Groq receives: one image_url block holding the image as a base64 data URL.
    sent = convert_to_openai_data_block(block)
    encoded = base64.b64encode(PNG).decode("ascii")
    assert sent == {
        "type": "image_url",
        "image_url": {"url": f"data:image/png;base64,{encoded}"},
    }


def test_the_messages_hold_no_text_from_the_job_or_the_listing(tmp_path: Path) -> None:
    feed = _feed_with_image(tmp_path)
    product = _product()
    image = spec_image(product, feed)
    assert isinstance(image, SpecImage)

    messages = transcription_messages(load_prompt(TRANSCRIBER_PROMPT_ID), image)

    text = " ".join(str(message.content) for message in messages).lower()
    for leaked in ("width", "dw-010 ", product.title.lower(), "42 db", "place settings"):
        assert leaked not in text, leaked


def test_the_same_image_gives_the_same_messages_for_any_product(tmp_path: Path) -> None:
    feed = _feed_with_image(tmp_path)
    first = spec_image(_product(), feed)
    other = spec_image(_product().model_copy(update={"product_id": "DW-099"}), feed)
    assert isinstance(first, SpecImage)
    assert isinstance(other, SpecImage)
    prompt = load_prompt(TRANSCRIBER_PROMPT_ID)

    assert transcription_messages(prompt, first) == transcription_messages(prompt, other)


def test_a_replys_text_is_the_transcript() -> None:
    reply = AIMessage("Brightwell Prime Dishwasher\nSpecifications\nWidth 55.5 cm\nNoise 42 dB")

    assert parse_transcript(reply) == Transcript(
        text="Brightwell Prime Dishwasher\nSpecifications\nWidth 55.5 cm\nNoise 42 dB"
    )


def test_an_empty_reply_is_unreadable() -> None:
    for reply in (AIMessage(""), AIMessage("   \n ")):
        result = parse_transcript(reply)

        assert isinstance(result, UnreadableImage)
        assert "couldn't be read" in result.reason

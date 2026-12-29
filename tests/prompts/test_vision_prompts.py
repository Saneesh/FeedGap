"""Tests for stage 8's prompts: what each must tell its model, and what it must leave out.

- `transcriber/v1` copies a spec image's text. It names no field, so it can't bend its reading
  towards the answer a job is looking for, and one transcript serves every field of a product.
- `image_critic/v1` judges a claim against the image alone, as an independent check of the
  transcription.
- `fixer/v2` is `fixer/v1` with one more source, `image`. `fixer/v1` stays as it was, so stage 7's
  results replay from the response cache.
"""

import hashlib

from feedgap.prompts.loader import load_prompt, shipped_prompts_folder

# The SHA-256 of `fixer/v1.md` as stage 7 used it. A prompt file is never edited once used.
FIXER_V1_SHA256 = "a68e72f413c8fde3eab8137703a2afca0bbbd89b86be7b38e03e5eb62234e21d"

# Field names from the shipped packs; the transcription prompt must mention none of them.
FIELD_WORDS = ("width", "height", "depth", "noise", "capacity", "place settings", "spin speed")


def test_the_three_prompts_load_with_their_ids() -> None:
    for prompt_id in ("transcriber/v1", "image_critic/v1", "fixer/v2"):
        assert load_prompt(prompt_id).id == prompt_id


def test_transcriber_v1_asks_for_the_text_as_written_one_line_per_row() -> None:
    text = load_prompt("transcriber/v1").text.lower()

    assert "as it is written" in text
    assert "one line per" in text
    assert "row" in text


def test_transcriber_v1_names_no_field_and_no_tool() -> None:
    text = load_prompt("transcriber/v1").text.lower()

    for word in FIELD_WORDS:
        assert word not in text, word
    assert "submit_" not in text
    # No placeholder for a job's field: the prompt is the same text for every image.
    assert "{" not in text


def test_image_critic_v1_judges_only_against_the_image() -> None:
    text = load_prompt("image_critic/v1").text.lower()

    assert "judge only against the image" in text
    assert "submit_verdict" in text
    assert "reject" in text


def test_fixer_v2_keeps_fixer_v1s_rules_and_adds_the_image_source() -> None:
    v2 = load_prompt("fixer/v2").text.lower()

    assert "never guess" in v2
    assert "not found" in v2
    assert "copied exactly" in v2
    assert "submit_answer" in v2
    for source in ("title", "bullets", "description", "image"):
        assert source in v2
    assert "transcript" in v2
    assert "one line of the transcript" in v2


def test_fixer_v1_is_unchanged() -> None:
    path = shipped_prompts_folder() / "fixer" / "v1.md"

    assert hashlib.sha256(path.read_bytes()).hexdigest() == FIXER_V1_SHA256

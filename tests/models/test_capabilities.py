"""Tests for what the capabilities file says about reading images (stage 8).

A model reads images only if the file says so. Every other model, including one the file doesn't
list, is treated as text-only, so a vision call is never sent to a model that can't take it.
"""

import pytest

from feedgap.config.model_ref import ModelRef
from feedgap.models.clients import CapabilitiesFile, ModelCapabilities, load_capabilities

QWEN = ModelRef(provider="groq", model_id="qwen/qwen3.8-27b")
GPT_OSS_20B = ModelRef(provider="groq", model_id="openai/gpt-oss-20b")
UNLISTED = ModelRef(provider="groq", model_id="not-in-the-file")


def test_the_shipped_vision_model_reads_images_at_2048_tokens() -> None:
    capabilities = load_capabilities()

    assert capabilities.reads_images(QWEN)
    assert capabilities.image_tokens_of(QWEN) == 2048


def test_the_shipped_vision_model_names_its_source_and_check_date() -> None:
    entry = load_capabilities().models["groq:qwen/qwen3.8-27b"]

    assert entry.source is not None
    assert entry.source.startswith("https://console.groq.com/")
    assert entry.checked_on == "2026-12-29"


def test_a_listed_model_without_the_fields_reads_no_images() -> None:
    capabilities = load_capabilities()

    assert not capabilities.reads_images(GPT_OSS_20B)
    assert capabilities.image_tokens_of(GPT_OSS_20B) is None


def test_a_model_the_file_does_not_list_reads_no_images() -> None:
    capabilities = load_capabilities()

    assert not capabilities.reads_images(UNLISTED)
    assert capabilities.image_tokens_of(UNLISTED) is None


def test_the_new_fields_default_to_text_only() -> None:
    entry = ModelCapabilities()

    assert entry.vision is False
    assert entry.image_tokens is None


def test_a_vision_model_must_say_how_many_tokens_an_image_counts_as() -> None:
    # A model that reads images but has no image token count would leave the gateway's estimate
    # without a number to use, so the file refuses that combination when it loads.
    raw = {
        "checked_on": "2026-12-29",
        "source": "test",
        "models": {"groq:some-vision-model": {"vision": True}},
    }

    with pytest.raises(ValueError, match="image_tokens"):
        CapabilitiesFile.model_validate(raw)

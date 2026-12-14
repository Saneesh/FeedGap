import pytest

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef, parse_model_ref

SETTING = "FEEDGAP_DEFAULT_MODEL"


def test_valid_reference_is_split_into_provider_and_model_id() -> None:
    assert parse_model_ref("groq:some-model", SETTING) == ModelRef(
        provider="groq", model_id="some-model"
    )


def test_model_id_may_contain_colons() -> None:
    ref = parse_model_ref("groq:family:size", SETTING)

    assert ref == ModelRef(provider="groq", model_id="family:size")


def test_model_ref_is_immutable() -> None:
    ref = parse_model_ref("groq:some-model", SETTING)

    with pytest.raises(AttributeError):
        ref.provider = "openai"  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.parametrize("value", ["some-model", "groq:", ":some-model", ""])
def test_malformed_reference_is_rejected(value: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_model_ref(value, SETTING)

    message = str(excinfo.value)
    assert SETTING in message
    assert "<provider>:<model-id>" in message


@pytest.mark.parametrize("provider", ["groq", "openai", "anthropic", "google"])
def test_supported_provider_is_accepted(provider: str) -> None:
    assert parse_model_ref(f"{provider}:some-model", SETTING).provider == provider


@pytest.mark.parametrize("value", ["acme:some-model", "Groq:some-model"])
def test_unsupported_provider_is_rejected_with_supported_list(value: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_model_ref(value, SETTING)

    message = str(excinfo.value)
    assert SETTING in message
    for provider in ("groq", "openai", "anthropic", "google"):
        assert provider in message

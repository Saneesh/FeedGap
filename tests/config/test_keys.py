import pytest

from feedgap.config.errors import ConfigError
from feedgap.config.keys import PROVIDER_KEY_SETTINGS
from feedgap.config.model_ref import SUPPORTED_PROVIDERS
from feedgap.config.settings import load_settings


def configure(monkeypatch: pytest.MonkeyPatch, **variables: str) -> None:
    for name, value in variables.items():
        monkeypatch.setenv(name, value)


def test_all_groq_setup_needs_only_the_groq_key(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:m", GROQ_API_KEY="test-groq-key")

    settings = load_settings()

    assert set(settings.api_keys) == {"groq"}


def test_role_on_a_provider_without_key_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:m",
        GROQ_API_KEY="test-groq-key",
        FEEDGAP_MODEL_CRITIC="anthropic:strong",
    )

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    message = str(excinfo.value)
    assert "anthropic" in message
    assert "critic" in message
    assert "ANTHROPIC_API_KEY" in message


def test_unused_provider_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:m",
        GROQ_API_KEY="test-groq-key",
        FEEDGAP_MODEL_CRITIC="anthropic:strong",
        ANTHROPIC_API_KEY="test-anthropic-key",
    )

    assert set(load_settings().api_keys) == {"groq", "anthropic"}


def test_empty_key_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:m", GROQ_API_KEY="")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert "GROQ_API_KEY" in str(excinfo.value)


def test_every_missing_key_is_reported_together(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:m", FEEDGAP_MODEL_CRITIC="anthropic:s")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert len(excinfo.value.problems) == 2


def test_every_supported_provider_has_a_key_setting() -> None:
    assert set(PROVIDER_KEY_SETTINGS) == set(SUPPORTED_PROVIDERS)

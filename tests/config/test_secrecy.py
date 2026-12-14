import pytest

from feedgap.config.errors import ConfigError
from feedgap.config.settings import load_settings

GROQ_KEY = "gsk-test-secret-value"
ANTHROPIC_KEY = "sk-ant-test-secret-value"


def test_settings_as_text_show_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:m")
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)

    settings = load_settings()

    assert GROQ_KEY not in str(settings)
    assert GROQ_KEY not in repr(settings)


def test_error_raised_while_keys_are_set_shows_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:m")
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ANTHROPIC_KEY)
    monkeypatch.setenv("FEEDGAP_MODEL_CRITC", "anthropic:s")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert GROQ_KEY not in str(excinfo.value)
    assert ANTHROPIC_KEY not in str(excinfo.value)


def test_key_pasted_into_a_model_setting_is_not_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", GROQ_KEY)

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    message = str(excinfo.value)
    assert GROQ_KEY not in message
    assert "FEEDGAP_DEFAULT_MODEL" in message

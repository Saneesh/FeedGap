from pathlib import Path

import pytest

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import load_settings


def write_env(folder: Path, text: str) -> None:
    (folder / ".env").write_text(text)


def test_tests_never_see_the_real_env_file(isolated_settings: Path) -> None:
    assert Path.cwd() == isolated_settings
    assert not (isolated_settings / ".env").exists()


def test_missing_default_model_is_rejected() -> None:
    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert "FEEDGAP_DEFAULT_MODEL" in str(excinfo.value)


def test_empty_default_model_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert "FEEDGAP_DEFAULT_MODEL" in str(excinfo.value)


def test_settings_are_read_from_the_env_file(isolated_settings: Path) -> None:
    write_env(isolated_settings, "FEEDGAP_DEFAULT_MODEL=groq:from-file\nGROQ_API_KEY=k\n")

    settings = load_settings()

    assert settings.default_model == ModelRef(provider="groq", model_id="from-file")
    assert settings.models[Role.PERSONA] == ModelRef(provider="groq", model_id="from-file")


def test_environment_overrides_the_env_file(
    isolated_settings: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(isolated_settings, "FEEDGAP_DEFAULT_MODEL=groq:from-file\nGROQ_API_KEY=k\n")
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:from-environment")

    assert load_settings().default_model.model_id == "from-environment"


def test_role_override_is_read_from_the_env_file(isolated_settings: Path) -> None:
    write_env(
        isolated_settings,
        "FEEDGAP_DEFAULT_MODEL=groq:default\nFEEDGAP_MODEL_CRITIC=anthropic:strong\n"
        "GROQ_API_KEY=k\nANTHROPIC_API_KEY=k\n",
    )

    settings = load_settings()

    assert settings.models[Role.CRITIC] == ModelRef(provider="anthropic", model_id="strong")
    assert settings.models[Role.FIXER] == ModelRef(provider="groq", model_id="default")


def test_role_typo_in_the_env_file_is_rejected(isolated_settings: Path) -> None:
    write_env(isolated_settings, "FEEDGAP_DEFAULT_MODEL=groq:default\nFEEDGAP_MODEL_CRITC=groq:m\n")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert "FEEDGAP_MODEL_CRITC" in str(excinfo.value)


def test_default_and_role_problems_are_reported_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEEDGAP_MODEL_CRITC", "groq:m")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    assert len(excinfo.value.problems) == 2


# The reasoning effort (stage 6): how hard a reasoning model thinks before it answers. Unset means
# none is sent, and the provider's default applies.


def test_reasoning_effort_is_unset_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:some-model")
    monkeypatch.setenv("GROQ_API_KEY", "k")

    assert load_settings().reasoning_effort is None


def test_reasoning_effort_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:some-model")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("FEEDGAP_REASONING_EFFORT", "low")

    assert load_settings().reasoning_effort == "low"


def test_an_unknown_reasoning_effort_fails_listing_the_allowed_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:some-model")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("FEEDGAP_REASONING_EFFORT", "max")

    with pytest.raises(ConfigError) as excinfo:
        load_settings()

    message = str(excinfo.value)
    assert "FEEDGAP_REASONING_EFFORT" in message
    for effort in ("low", "medium", "high"):
        assert effort in message

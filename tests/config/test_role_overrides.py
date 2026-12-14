import pytest

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role, parse_role_overrides


def test_role_settings_become_overrides() -> None:
    overrides = parse_role_overrides({"FEEDGAP_MODEL_CRITIC": "anthropic:strong-model"})

    assert overrides == {Role.CRITIC: ModelRef(provider="anthropic", model_id="strong-model")}


def test_unrelated_variables_are_ignored() -> None:
    assert parse_role_overrides({"PATH": "/usr/bin", "FEEDGAP_DEFAULT_MODEL": "groq:m"}) == {}


def test_empty_role_setting_counts_as_not_set() -> None:
    assert parse_role_overrides({"FEEDGAP_MODEL_CRITIC": ""}) == {}


def test_setting_names_are_case_insensitive() -> None:
    overrides = parse_role_overrides({"feedgap_model_critic": "groq:m"})

    assert overrides == {Role.CRITIC: ModelRef(provider="groq", model_id="m")}


def test_unknown_role_is_rejected_with_valid_roles() -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_role_overrides({"FEEDGAP_MODEL_CRITC": "groq:m"})

    message = str(excinfo.value)
    assert "FEEDGAP_MODEL_CRITC" in message
    for role in ("persona", "fixer", "vision", "critic", "guard"):
        assert role in message


def test_every_problem_is_reported_together() -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_role_overrides({"FEEDGAP_MODEL_CRITC": "groq:m", "FEEDGAP_MODEL_FIXER": "no-colon"})

    assert len(excinfo.value.problems) == 2

import pytest

from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role, resolve_models

DEFAULT = ModelRef(provider="groq", model_id="default-model")
STRONG = ModelRef(provider="anthropic", model_id="strong-model")


def test_roles_are_the_five_pipeline_roles() -> None:
    assert [role.value for role in Role] == ["persona", "fixer", "vision", "critic", "guard"]


def test_every_role_uses_the_default_when_nothing_is_overridden() -> None:
    resolved = resolve_models(DEFAULT, {})

    assert resolved == dict.fromkeys(Role, DEFAULT)


def test_override_changes_only_its_own_role() -> None:
    resolved = resolve_models(DEFAULT, {Role.CRITIC: STRONG})

    assert resolved[Role.CRITIC] == STRONG
    assert all(resolved[role] == DEFAULT for role in Role if role is not Role.CRITIC)


def test_resolution_leaves_its_input_unchanged() -> None:
    overrides = {Role.CRITIC: STRONG}

    resolve_models(DEFAULT, overrides)

    assert overrides == {Role.CRITIC: STRONG}


def test_resolved_mapping_cannot_be_modified() -> None:
    resolved = resolve_models(DEFAULT, {})

    with pytest.raises(TypeError):
        resolved[Role.CRITIC] = STRONG  # pyright: ignore[reportIndexIssue]

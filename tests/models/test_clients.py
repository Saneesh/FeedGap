"""Tests for building a chat model client for a pipeline role.

None of these tests sends a request: building a client only prepares it.
"""

import socket
from typing import Any

import pytest
from langchain_groq import ChatGroq

from feedgap.config.errors import ConfigError
from feedgap.config.roles import Role
from feedgap.config.settings import Settings, load_settings
from feedgap.models.clients import (
    MAX_OUTPUT_TOKENS,
    MAX_RETRIES,
    TIMEOUT_SECONDS,
    chat_model_for,
    load_capabilities,
)
from feedgap.pricing.prices import load_shipped_prices

GROQ_KEY = "gsk-test-secret-value"


def settings_with(monkeypatch: pytest.MonkeyPatch, **variables: str) -> Settings:
    """Load settings from these environment variables only; the conftest hides all others."""
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    return load_settings()


def test_persona_on_groq_uses_its_model_and_fixed_options(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:some-model", GROQ_API_KEY=GROQ_KEY
    )

    client = chat_model_for(Role.PERSONA, settings)

    assert isinstance(client, ChatGroq)
    assert client.model_name == "some-model"
    # We pass temperature 0. ChatGroq itself replaces exactly 0 with 1e-8 before sending (a
    # workaround in langchain-groq for Groq's API), which is still "always the most likely reply".
    assert client.temperature is not None
    assert client.temperature <= 1e-8
    assert client.request_timeout == TIMEOUT_SECONDS
    # Only the gateway retries, so every retry is counted and logged.
    assert client.max_retries == MAX_RETRIES == 0
    assert client.max_tokens == MAX_OUTPUT_TOKENS == 1024
    assert client.groq_api_key is not None
    assert client.groq_api_key.get_secret_value() == GROQ_KEY


def test_role_with_its_own_model_gets_a_different_client(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:default-model",
        FEEDGAP_MODEL_CRITIC="groq:critic-model",
        GROQ_API_KEY=GROQ_KEY,
    )

    persona = chat_model_for(Role.PERSONA, settings)
    critic = chat_model_for(Role.CRITIC, settings)

    assert isinstance(persona, ChatGroq)
    assert isinstance(critic, ChatGroq)
    assert (persona.model_name, critic.model_name) == ("default-model", "critic-model")


def test_provider_without_a_client_fails_naming_provider_role_and_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = settings_with(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:default-model",
        FEEDGAP_MODEL_CRITIC="anthropic:strong-model",
        GROQ_API_KEY=GROQ_KEY,
        ANTHROPIC_API_KEY="sk-ant-test-secret",
    )

    with pytest.raises(ConfigError) as error:
        chat_model_for(Role.CRITIC, settings)

    message = str(error.value)
    assert "anthropic" in message
    assert "critic" in message
    assert "langchain-anthropic" in message
    assert "sk-ant-test-secret" not in message


def test_building_a_client_makes_no_network_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:some-model", GROQ_API_KEY=GROQ_KEY
    )

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("building a client must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)

    assert isinstance(chat_model_for(Role.PERSONA, settings), ChatGroq)


def test_key_is_not_in_the_text_form_of_the_client(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:some-model", GROQ_API_KEY=GROQ_KEY
    )

    client = chat_model_for(Role.PERSONA, settings)

    assert GROQ_KEY not in str(client)
    assert GROQ_KEY not in repr(client)


# The reasoning effort (stage 6). A model accepts one only if the capabilities file says so; the
# check runs when the client is built, so a wrong setting fails before any call.


def test_effort_low_on_gpt_oss_20b_is_set_on_the_client(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:openai/gpt-oss-20b",
        GROQ_API_KEY=GROQ_KEY,
        FEEDGAP_REASONING_EFFORT="low",
    )

    client = chat_model_for(Role.PERSONA, settings)

    assert isinstance(client, ChatGroq)
    assert client.reasoning_effort == "low"


def test_no_effort_sets_none_on_the_client(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:openai/gpt-oss-20b", GROQ_API_KEY=GROQ_KEY
    )

    client = chat_model_for(Role.PERSONA, settings)

    assert isinstance(client, ChatGroq)
    assert client.reasoning_effort is None


def test_effort_on_a_model_the_capabilities_file_does_not_list_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = settings_with(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:some-model",
        GROQ_API_KEY=GROQ_KEY,
        FEEDGAP_REASONING_EFFORT="low",
    )

    with pytest.raises(ConfigError) as excinfo:
        chat_model_for(Role.PERSONA, settings)

    message = str(excinfo.value)
    assert "groq:some-model" in message
    assert "accepts no reasoning effort" in message


def test_every_model_in_the_capabilities_file_has_a_price() -> None:
    priced = load_shipped_prices().models

    for model in load_capabilities().models:
        assert model in priced, model


# The vision role (stage 8). Its model must read images, by the capabilities file, or building its
# client fails before any call, naming the setting to change.


def test_vision_on_the_default_model_fails_naming_the_setting_and_a_vision_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:openai/gpt-oss-20b", GROQ_API_KEY=GROQ_KEY
    )

    with pytest.raises(ConfigError) as excinfo:
        chat_model_for(Role.VISION, settings)

    message = str(excinfo.value)
    assert "vision" in message
    assert "groq:openai/gpt-oss-20b" in message
    assert "FEEDGAP_MODEL_VISION" in message
    assert "groq:qwen/qwen3.8-27b" in message


def test_vision_on_qwen_builds_with_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_with(
        monkeypatch,
        FEEDGAP_DEFAULT_MODEL="groq:openai/gpt-oss-20b",
        FEEDGAP_MODEL_VISION="groq:qwen/qwen3.8-27b",
        GROQ_API_KEY=GROQ_KEY,
    )

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("building a client must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)

    client = chat_model_for(Role.VISION, settings)

    assert isinstance(client, ChatGroq)
    assert client.model_name == "qwen/qwen3.8-27b"


@pytest.mark.parametrize("role", [Role.PERSONA, Role.FIXER, Role.CRITIC, Role.GUARD])
def test_other_roles_are_not_checked_for_images(
    monkeypatch: pytest.MonkeyPatch, role: Role
) -> None:
    settings = settings_with(
        monkeypatch, FEEDGAP_DEFAULT_MODEL="groq:openai/gpt-oss-20b", GROQ_API_KEY=GROQ_KEY
    )

    assert isinstance(chat_model_for(role, settings), ChatGroq)

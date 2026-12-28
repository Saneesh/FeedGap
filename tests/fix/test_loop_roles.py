from types import MappingProxyType

from fix_fakes import CRITIC_REF, FIXER_REF, GOOD, JOB, PRODUCT, answer, roles, verdict
from langchain_core.messages import AIMessage
from langchain_groq import ChatGroq
from pydantic import SecretStr

from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.fix.loop import role_models, run_fix_job
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import Gateway
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


def test_a_jobs_calls_share_one_run_id_with_runners_fixer_and_critic() -> None:
    seen: list[CallContext] = []

    def on_reply(key: str, context: CallContext, reply: AIMessage) -> None:
        seen.append(context)

    fixer, critic, _, _ = roles([answer(GOOD)], [verdict(True)])
    result = run_fix_job(
        JOB, PRODUCT, PACK, fixer=fixer, critic=critic, gateway=Gateway(on_reply=on_reply)
    )

    assert [context.run_id for context in seen] == [result.run_id, result.run_id]
    assert [context.run.runner for context in seen] == ["fixer", "critic"]
    assert [context.model for context in seen] == [FIXER_REF, CRITIC_REF]
    assert {context.run.merchant_id for context in seen} == {"demo"}
    assert {context.reasoning_effort for context in seen} == {None}


def settings(effort: str | None) -> Settings:
    default = ModelRef(provider="groq", model_id="openai/gpt-oss-20b")
    fixer = ModelRef(provider="groq", model_id="openai/gpt-oss-120b")
    models = {role: default for role in Role} | {Role.FIXER: fixer}
    return Settings(
        default_model=default,
        models=MappingProxyType(models),
        api_keys=MappingProxyType({"groq": SecretStr("test-key-not-real")}),
        reasoning_effort=effort,
    )


def test_each_role_uses_its_own_model() -> None:
    fixer, critic = role_models(settings(None))

    assert fixer.ref == ModelRef(provider="groq", model_id="openai/gpt-oss-120b")
    assert critic.ref == ModelRef(provider="groq", model_id="openai/gpt-oss-20b")
    assert (fixer.prompt.id, critic.prompt.id) == ("fixer/v1", "critic/v1")


def test_neither_client_sends_the_shoppers_reasoning_effort() -> None:
    fixer, critic = role_models(settings("high"))

    for role in (fixer, critic):
        assert isinstance(role.model, ChatGroq)
        assert role.model.reasoning_effort is None

"""Tests for an image job in the loop (stage 8), with scripted models and no network.

An image job first transcribes the product's spec image, once, before round 1. Then the stage 7
rounds run, with the transcript as one more source. A claim from `image` goes to the image Critic,
which reads the image; a claim from the listing's text still goes to the stage 7 Critic.
"""

from decimal import Decimal
from pathlib import Path

from fix_fakes import (
    CRITIC_REF,
    GOOD,
    JOB,
    NOT_FOUND,
    PRODUCT,
    ScriptedModel,
    answer,
    roles,
    verdict,
)
from langchain_core.messages import AIMessage

from feedgap.catalog.product import Product
from feedgap.config.model_ref import ModelRef
from feedgap.fix.claim import Claim
from feedgap.fix.critic import IMAGE_CRITIC_PROMPT_ID
from feedgap.fix.fixer import FIXER_IMAGE_PROMPT_ID
from feedgap.fix.loop import ImagePass, JobResult, Outcome, RoleModel, run_fix_job
from feedgap.fix.vision import TRANSCRIBER_PROMPT_ID
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PACK = load_packs()["dishwasher"]
VISION_REF = ModelRef(provider="groq", model_id="qwen/qwen3.8-27b")
TRANSCRIPT = "Brightwell Studio Dishwasher\nSpecifications\nWidth 56.5 cm\nDepth 60 cm"
IMAGE_CLAIM = {
    "found": True,
    "value": "56.5",
    "unit": "cm",
    "source": "image",
    "quote": "Width 56.5 cm",
}

Script = list[AIMessage | Exception]


class _Run:
    """One image job's result, with each scripted model to count and read its calls."""

    def __init__(
        self, tmp_path: Path, fixer: Script, critic: Script, vision: Script, *, image: bool = True
    ) -> None:
        feed = tmp_path / "feed.jsonl"
        (tmp_path / "images").mkdir()
        (tmp_path / "images" / "DW-016.png").write_bytes(b"\x89PNG fake")
        product: Product = PRODUCT.model_copy(
            update={"images": ("images/DW-016.png",) if image else ()}
        )
        fixer_role, critic_role, self.fixer, self.critic = roles(fixer, critic)
        # The transcription and the image Critic share the vision role's one model, as in a run.
        self.vision = ScriptedModel(replies=vision)
        image_pass = ImagePass(
            feed=feed,
            transcriber=RoleModel(
                model=self.vision, ref=VISION_REF, prompt=load_prompt(TRANSCRIBER_PROMPT_ID)
            ),
            critic=RoleModel(
                model=self.vision, ref=VISION_REF, prompt=load_prompt(IMAGE_CRITIC_PROMPT_ID)
            ),
        )
        image_fixer = RoleModel(
            model=fixer_role.model, ref=fixer_role.ref, prompt=load_prompt(FIXER_IMAGE_PROMPT_ID)
        )
        self.result: JobResult = run_fix_job(
            JOB, product, PACK, fixer=image_fixer, critic=critic_role, image=image_pass
        )

    def counts(self) -> tuple[int, int, int]:
        return len(self.vision.received), len(self.fixer.received), len(self.critic.received)


def test_accepted_in_round_one_is_three_calls_vision_fixer_critic(tmp_path: Path) -> None:
    run = _Run(tmp_path, [answer(IMAGE_CLAIM)], [], [AIMessage(TRANSCRIPT), verdict(True)])

    assert run.result.outcome is Outcome.PROPOSED
    assert run.result.claim == Claim(
        value=Decimal("56.5"), unit="cm", source="image", quote="Width 56.5 cm"
    )
    assert run.counts() == (2, 1, 0)
    (only,) = run.result.rounds
    assert [call.role for call in only.calls] == ["vision", "fixer", "critic"]
    assert [call.prompt_id for call in only.calls] == [
        "transcriber/v1",
        "fixer/v2",
        "image_critic/v1",
    ]
    assert [call.model for call in only.calls] == [
        "groq:qwen/qwen3.8-27b",
        "groq:openai/gpt-oss-20b",
        "groq:qwen/qwen3.8-27b",
    ]
    assert run.result.image == "images/DW-016.png"
    assert run.result.transcript == TRANSCRIPT


def test_the_fixer_sees_the_transcript_and_the_critic_sees_the_image(tmp_path: Path) -> None:
    run = _Run(tmp_path, [answer(IMAGE_CLAIM)], [], [AIMessage(TRANSCRIPT), verdict(True)])

    fixer_request = run.fixer.received[0][1].content
    assert isinstance(fixer_request, str)
    assert TRANSCRIPT in fixer_request
    critic_request = run.vision.received[1][1].content
    assert isinstance(critic_request, list)
    assert any(isinstance(block, dict) and block.get("type") == "image" for block in critic_request)
    assert "Depth 60 cm" not in str(critic_request)


def test_a_value_the_image_does_not_state_is_two_calls_and_not_found(tmp_path: Path) -> None:
    run = _Run(tmp_path, [answer(NOT_FOUND)], [], [AIMessage(TRANSCRIPT)])

    assert run.result.outcome is Outcome.NOT_FOUND
    assert run.counts() == (1, 1, 0)
    (only,) = run.result.rounds
    assert [call.role for call in only.calls] == ["vision", "fixer"]


def test_round_two_does_not_transcribe_again(tmp_path: Path) -> None:
    run = _Run(
        tmp_path,
        [answer(IMAGE_CLAIM), answer(IMAGE_CLAIM)],
        [],
        [AIMessage(TRANSCRIPT), verdict(False, "Unclear."), verdict(True)],
    )

    assert run.result.outcome is Outcome.PROPOSED
    assert run.counts() == (3, 2, 0)
    first, second = run.result.rounds
    assert [call.role for call in first.calls] == ["vision", "fixer", "critic"]
    assert [call.role for call in second.calls] == ["fixer", "critic"]


def test_no_image_ends_not_found_with_no_call(tmp_path: Path) -> None:
    run = _Run(tmp_path, [], [], [], image=False)

    assert run.result.outcome is Outcome.NOT_FOUND
    assert run.counts() == (0, 0, 0)
    assert run.result.reason == "Product DW-016 has no image."
    assert run.result.rounds == ()


def test_an_empty_transcript_ends_not_found_with_no_fixer_call(tmp_path: Path) -> None:
    run = _Run(tmp_path, [], [], [AIMessage("")])

    assert run.result.outcome is Outcome.NOT_FOUND
    assert run.counts() == (1, 0, 0)
    assert run.result.reason is not None
    assert "couldn't be read" in run.result.reason
    (only,) = run.result.rounds
    assert [call.role for call in only.calls] == ["vision"]


def test_a_failed_transcription_ends_error(tmp_path: Path) -> None:
    run = _Run(tmp_path, [], [], [RuntimeError("provider down")])

    assert run.result.outcome is Outcome.ERROR
    assert run.result.error == "RuntimeError: provider down"
    assert run.counts() == (1, 0, 0)


def test_a_text_claim_in_an_image_job_goes_to_the_stage_7_critic(tmp_path: Path) -> None:
    run = _Run(tmp_path, [answer(GOOD)], [verdict(True)], [AIMessage(TRANSCRIPT)])

    assert run.result.outcome is Outcome.PROPOSED
    assert run.counts() == (1, 1, 1)
    (only,) = run.result.rounds
    critic_call = only.calls[-1]
    assert critic_call.prompt_id == "critic/v1"
    assert critic_call.model == f"{CRITIC_REF.provider}:{CRITIC_REF.model_id}"


def test_a_text_job_is_unchanged(tmp_path: Path) -> None:
    fixer, critic, fixer_model, _ = roles([answer(GOOD)], [verdict(True)])

    result = run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic)

    assert result.outcome is Outcome.PROPOSED
    assert (result.image, result.transcript, result.reason) == (None, None, None)
    assert [call.role for call in result.rounds[0].calls] == ["fixer", "critic"]
    assert "transcrib" not in str(fixer_model.received[0][1].content)

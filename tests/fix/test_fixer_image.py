"""Tests for the Fixer in an image job (stage 8).

The Fixer stays on the cheap text model and never sees the image. It sees what a text job shows,
plus the image's transcript, marked as text a model copied from the spec image, and it may name
`image` as its claim's source. A text job keeps `fixer/v1`, and `image` stays an unknown source
there, so stage 7's results are unchanged.
"""

from decimal import Decimal

from fix_fakes import JOB, PRODUCT, answer, roles, verdict
from langchain_core.messages import BaseMessage, HumanMessage

from feedgap.fix.claim import IMAGE_JOB_SOURCES, IMAGE_SOURCE, SOURCES, Claim
from feedgap.fix.evidence import check_claim
from feedgap.fix.fixer import (
    FIXER_IMAGE_PROMPT_ID,
    FIXER_PROMPT_ID,
    SubmitAnswer,
    SubmitImageAnswer,
    answer_schema,
    fixer_messages,
    parse_answer,
)
from feedgap.fix.loop import RoleModel, run_fix_job
from feedgap.fix.vision import Transcript
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PACK = load_packs()["dishwasher"]
SPEC = PACK.field("width")
TRANSCRIPT = Transcript(text="Brightwell Studio Dishwasher\nSpecifications\nWidth 56.5 cm")
IMAGE_CLAIM = {
    "found": True,
    "value": "56.5",
    "unit": "cm",
    "source": "image",
    "quote": "Width 56.5 cm",
}


def _request(messages: tuple[BaseMessage, ...]) -> str:
    request = messages[1]
    assert isinstance(request, HumanMessage)
    assert isinstance(request.content, str)
    return request.content


def test_an_image_jobs_request_adds_the_transcript_under_a_marked_heading() -> None:
    text_job = fixer_messages(load_prompt(FIXER_PROMPT_ID), SPEC, PRODUCT)
    image_job = fixer_messages(load_prompt(FIXER_IMAGE_PROMPT_ID), SPEC, PRODUCT, TRANSCRIPT)

    request = _request(image_job)
    assert request.startswith(_request(text_job))
    heading = "Spec image transcript (a model transcribed this text from the product's spec image):"
    assert f"\n\n{heading}\n{TRANSCRIPT.text}" in request


def test_an_image_jobs_messages_hold_no_image() -> None:
    messages = fixer_messages(load_prompt(FIXER_IMAGE_PROMPT_ID), SPEC, PRODUCT, TRANSCRIPT)

    for message in messages:
        assert isinstance(message.content, str)
    assert "base64" not in _request(messages)


def test_a_text_jobs_messages_are_unchanged_by_the_transcript_parameter() -> None:
    prompt = load_prompt(FIXER_PROMPT_ID)

    assert fixer_messages(prompt, SPEC, PRODUCT) == fixer_messages(prompt, SPEC, PRODUCT, None)


def test_image_is_a_source_of_image_jobs_only() -> None:
    assert IMAGE_SOURCE == "image"
    assert IMAGE_SOURCE not in SOURCES
    assert (*SOURCES, IMAGE_SOURCE) == IMAGE_JOB_SOURCES


def test_submit_answer_accepts_image_as_a_source() -> None:
    parsed = parse_answer(answer(IMAGE_CLAIM))

    assert parsed == Claim(value=Decimal("56.5"), unit="cm", source="image", quote="Width 56.5 cm")


def test_in_a_text_job_image_fails_the_evidence_check_as_an_unknown_source() -> None:
    claim = parse_answer(answer(IMAGE_CLAIM))
    assert isinstance(claim, Claim)

    result = check_claim(claim, PRODUCT, PACK, "width")

    assert not result.passed
    assert result.reasons[0] == "'image' isn't a source; use title, bullets or description."


def test_the_image_jobs_tool_names_image_among_its_sources() -> None:
    assert answer_schema(image_job=False) is SubmitAnswer
    assert answer_schema(image_job=True) is SubmitImageAnswer
    source = SubmitImageAnswer.model_fields["source"].description or ""
    assert "image" in source
    # The text job's schema is unchanged, so stage 7's tool fingerprint and cache keys still hold.
    assert SubmitAnswer.model_fields["source"].description == "title, bullets or description."


def test_the_calls_of_a_fixer_on_fixer_v2_record_fixer_v2() -> None:
    fixer, critic, _, _ = roles([answer(IMAGE_CLAIM)], [verdict(True)])
    image_fixer = RoleModel(
        model=fixer.model, ref=fixer.ref, prompt=load_prompt(FIXER_IMAGE_PROMPT_ID)
    )

    result = run_fix_job(JOB, PRODUCT, PACK, fixer=image_fixer, critic=critic)

    fixer_calls = [call for r in result.rounds for call in r.calls if call.role == "fixer"]
    assert fixer_calls
    assert {call.prompt_id for call in fixer_calls} == {"fixer/v2"}

"""An image job's trace: the transcription is its first LLM span (stage 8).

Spans are collected in memory, and the response cache is a file in the test's own folder, so the
test needs no network.
"""

import json
from pathlib import Path

from fix_fakes import JOB, NOT_FOUND, PRODUCT, ScriptedModel, answer, roles, verdict
from langchain_core.messages import AIMessage
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from feedgap.config.model_ref import ModelRef
from feedgap.fix.critic import IMAGE_CRITIC_PROMPT_ID
from feedgap.fix.fixer import FIXER_IMAGE_PROMPT_ID
from feedgap.fix.jobs import FixJob
from feedgap.fix.loop import ImagePass, JobResult, RoleModel, run_fix_job
from feedgap.fix.vision import TRANSCRIBER_PROMPT_ID
from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.gateway import Gateway
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PACK = load_packs()["dishwasher"]
VISION_REF = ModelRef(provider="groq", model_id="qwen/qwen3.8-27b")
TRANSCRIPT = "Specifications\nWidth 56.5 cm\nHeight 85 cm"
IMAGE_CLAIM = {
    "found": True,
    "value": "56.5",
    "unit": "cm",
    "source": "image",
    "quote": "Width 56.5 cm",
}


def _image_pass(tmp_path: Path, vision: ScriptedModel) -> ImagePass:
    (tmp_path / "images").mkdir(exist_ok=True)
    (tmp_path / "images" / "DW-016.png").write_bytes(b"\x89PNG fake")
    return ImagePass(
        feed=tmp_path / "feed.jsonl",
        transcriber=RoleModel(
            model=vision, ref=VISION_REF, prompt=load_prompt(TRANSCRIBER_PROMPT_ID)
        ),
        critic=RoleModel(model=vision, ref=VISION_REF, prompt=load_prompt(IMAGE_CRITIC_PROMPT_ID)),
    )


def _image_fixer(fixer: RoleModel) -> RoleModel:
    return RoleModel(model=fixer.model, ref=fixer.ref, prompt=load_prompt(FIXER_IMAGE_PROMPT_ID))


PRODUCT_WITH_IMAGE = PRODUCT.model_copy(update={"images": ("images/DW-016.png",)})


def _attributes(span: ReadableSpan) -> dict[str, object]:
    return dict(span.attributes or {})


def _metadata(span: ReadableSpan) -> dict[str, object]:
    return json.loads(str(_attributes(span)["metadata"]))


def test_a_proposed_image_job_has_a_chain_span_and_three_llm_spans(tmp_path: Path) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    vision = ScriptedModel(replies=[AIMessage(TRANSCRIPT), verdict(True)])
    fixer, critic, _, _ = roles([answer(IMAGE_CLAIM)], [])

    result = run_fix_job(
        JOB,
        PRODUCT_WITH_IMAGE,
        PACK,
        fixer=_image_fixer(fixer),
        critic=critic,
        tracer=provider.get_tracer("t"),
        image=_image_pass(tmp_path, vision),
    )

    spans = exporter.get_finished_spans()
    (job,) = [span for span in spans if span.name == "fix_job"]
    calls = sorted(
        (span for span in spans if span.name == "model_call"), key=lambda s: s.start_time or 0
    )
    assert _attributes(job)["openinference.span.kind"] == "CHAIN"
    # The pass and the image label the job, so Phoenix can filter image jobs.
    assert _metadata(job) | {"run_id": "-"} == {
        "run_id": "-",
        "merchant_id": "demo",
        "product_id": "DW-016",
        "field": "width",
        "gap_kind": "missing",
        "outcome": "proposed",
        "pass": "image",
        "image": "images/DW-016.png",
    }
    assert job.context is not None
    assert result.trace_id == format(job.context.trace_id, "032x")
    assert [_attributes(span)["openinference.span.kind"] for span in calls] == ["LLM"] * 3
    assert all(span.parent and span.parent.span_id == job.context.span_id for span in calls)
    assert [_metadata(span)["role"] for span in calls] == ["vision", "fixer", "critic"]
    assert [_attributes(span)["llm.prompt_template.version"] for span in calls] == [
        "transcriber/v1",
        "fixer/v2",
        "image_critic/v1",
    ]
    assert [_attributes(span)["llm.model_name"] for span in calls] == [
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ]
    # The transcription's span names the image by path, never its data.
    content = str(_attributes(calls[0])["llm.input_messages.1.message.content"])
    assert content.startswith("[image images/DW-016.png, 9 bytes, sha256 ")


def test_a_second_job_on_the_same_image_records_its_transcription_as_cached(
    tmp_path: Path,
) -> None:
    gateway = Gateway(cache=ResponseCache(tmp_path / "cache.sqlite"))
    # One transcription reply only: the second job's must come from the cache.
    vision = ScriptedModel(replies=[AIMessage(TRANSCRIPT)])
    image = _image_pass(tmp_path, vision)
    height = FixJob(
        merchant_id=JOB.merchant_id,
        product_id=JOB.product_id,
        field="height",
        gap_kind=JOB.gap_kind,
    )
    results: list[JobResult] = []
    for job in (JOB, height):
        fixer, critic, _, _ = roles([answer(NOT_FOUND)], [])
        results.append(
            run_fix_job(
                job,
                PRODUCT_WITH_IMAGE,
                PACK,
                fixer=_image_fixer(fixer),
                critic=critic,
                gateway=gateway,
                image=image,
            )
        )

    assert len(vision.received) == 1
    first, second = (result.rounds[0].calls[0] for result in results)
    assert (first.role, first.cached) == ("vision", False)
    assert (second.role, second.cached) == ("vision", True)
    assert results[1].transcript == TRANSCRIPT

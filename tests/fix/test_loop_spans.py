"""A fix job's trace: one CHAIN span for the job, and an LLM span per Fixer or Critic call.

Spans are collected in memory, so the test needs no network.
"""

import json

from fix_fakes import DEPTH, GOOD, JOB, PRODUCT, answer, roles, verdict
from langchain_core.messages import AIMessage
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from feedgap.fix.loop import JobResult, run_fix_job
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


Script = list[AIMessage | Exception]


def traced(fixer: Script, critic: Script) -> tuple[JobResult, tuple[ReadableSpan, ...]]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    fixer_role, critic_role, _, _ = roles(fixer, critic)
    result = run_fix_job(
        JOB, PRODUCT, PACK, fixer=fixer_role, critic=critic_role, tracer=provider.get_tracer("t")
    )
    return result, exporter.get_finished_spans()


def attributes(span: ReadableSpan) -> dict[str, object]:
    return dict(span.attributes or {})


def metadata(span: ReadableSpan) -> dict[str, object]:
    return json.loads(str(attributes(span)["metadata"]))


def test_a_job_proposed_in_round_one_has_a_chain_span_and_two_llm_spans() -> None:
    result, spans = traced([answer(GOOD)], [verdict(True)])

    (job,) = [span for span in spans if span.name == "fix_job"]
    calls = sorted(
        (span for span in spans if span.name == "model_call"), key=lambda s: s.start_time or 0
    )
    assert job.context is not None
    assert attributes(job)["openinference.span.kind"] == "CHAIN"
    assert metadata(job) == {
        "run_id": result.run_id,
        "merchant_id": "demo",
        "product_id": "DW-016",
        "field": "width",
        "gap_kind": "missing",
        "outcome": "proposed",
    }
    assert result.trace_id == format(job.context.trace_id, "032x")
    assert [attributes(span)["openinference.span.kind"] for span in calls] == ["LLM", "LLM"]
    assert all(span.parent and span.parent.span_id == job.context.span_id for span in calls)
    assert [(metadata(s)["role"], metadata(s)["round"]) for s in calls] == [
        ("fixer", 1),
        ("critic", 1),
    ]
    assert [attributes(s)["llm.prompt_template.version"] for s in calls] == [
        "fixer/v1",
        "critic/v1",
    ]
    assert [attributes(s)["llm.model_name"] for s in calls] == [
        "openai/gpt-oss-20b",
        "critic-model",
    ]
    assert attributes(calls[0])["llm.token_count.prompt"] == 100


def test_a_second_round_is_labelled_round_two() -> None:
    _, spans = traced([answer(DEPTH), answer(GOOD)], [verdict(True)])

    calls = sorted(
        (span for span in spans if span.name == "model_call"), key=lambda s: s.start_time or 0
    )
    assert [(metadata(s)["role"], metadata(s)["round"]) for s in calls] == [
        ("fixer", 1),
        ("fixer", 2),
        ("critic", 2),
    ]


def test_an_error_marks_the_job_and_the_call_span() -> None:
    result, spans = traced([RuntimeError("boom")], [])

    (job,) = [span for span in spans if span.name == "fix_job"]
    (call,) = [span for span in spans if span.name == "model_call"]
    assert job.status.status_code is StatusCode.ERROR
    assert call.status.status_code is StatusCode.ERROR
    assert metadata(job)["outcome"] == "error"
    assert result.error == "RuntimeError: boom"


def test_without_a_tracer_the_job_has_no_trace_id() -> None:
    fixer, critic, _, _ = roles([answer(GOOD)], [verdict(True)])

    assert run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic).trace_id is None

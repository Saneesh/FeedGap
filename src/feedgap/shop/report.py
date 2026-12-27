"""The text `feedgap shop` prints: what is about to run, then what happened.

Plain functions that return lines, so the command stays thin and the format is easy to test.
"""

import json
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from feedgap.config.model_ref import ModelRef
from feedgap.pricing.cost import decimal_text, total_cost
from feedgap.pricing.prices import ModelPrice
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.rerank import Reranker
from feedgap.shop.agent import RunRecord, Step
from feedgap.shop.missions import Mission

# Tool results can be long (a search lists up to 25 products). The screen shows the start of each;
# the run record keeps the whole text.
MAX_RESULT_CHARS = 240


def run_header(
    mission: Mission,
    model: ModelRef,
    prompt_id: str,
    max_steps: int,
    search: str = "keyword only, no reranker",
    persona_id: str | None = None,
    budget: str = "none",
    runner: str = "agent",
    reasoning_effort: str | None = None,
) -> list[str]:
    """What is about to run, printed before the first model call."""
    return [
        f"Mission:  {mission.id} ({mission.category})",
        f"Request:  {mission.request}",
        f"Model:    {model.provider}:{model.model_id}",
        f"Prompt:   {prompt_id}",
        f"Persona:  {persona_id or 'none'}",
        f"Runner:   {runner}",
        f"Effort:   {reasoning_effort or 'provider default'}",
        f"Steps:    at most {max_steps}",
        f"Search:   {search}",
        f"Budget:   {budget}",
        "",
    ]


def budget_description(run_budget: Decimal, price: ModelPrice | None) -> str:
    """The run cap as the header shows it. An unpriced model has no cap: its cost is unknown."""
    if price is None:
        return "cost unknown, uncapped"
    return f"${run_budget} per run"


def search_description(embedder: Embedder | None, reranker: Reranker | None) -> str:
    """How `search_text` ranks in this run: `keyword only, no reranker`, or the models it uses."""
    method = f"hybrid (keyword + {embedder.model_name})" if embedder else "keyword only"
    rerank = f"reranker {reranker.model_name}" if reranker else "no reranker"
    return f"{method}, {rerank}"


def run_report(record: RunRecord) -> list[str]:
    """Each step, then how the run ended and the pick."""
    lines: list[str] = []
    for number, step in enumerate(record.steps, start=1):
        lines += _step_lines(number, step)
    lines.append(f"Outcome:  {record.outcome}")
    if record.error:
        lines.append(f"Error:    {record.error}")
    if record.pick:
        pick = record.pick
        lines.append(f"Pick:     {pick.product_id or 'no product'}")
        lines += [f"  confirmed:   {fact}" for fact in pick.confirmed]
        lines += [f"  unconfirmed: {fact}" for fact in pick.unconfirmed]
        lines.append(f"  reasons:     {pick.reasons}")
    lines.append(f"Run ID:   {record.run_id}")
    return lines


def run_cost_lines(record: RunRecord) -> list[str]:
    """The run's total cost and trace ID, printed after the report."""
    cost = total_cost(step.cost for step in record.steps)
    return [
        f"Cost:     ${decimal_text(cost)}"
        if cost is not None
        else "Cost:     none (unpriced model or tokens not reported)",
        f"Trace ID: {record.trace_id or 'none (not traced)'}",
    ]


def run_version_lines(record: RunRecord) -> list[str]:
    """What the run was made with: runner, prompt and tool fingerprints, code and price versions."""
    return [
        f"Runner:   {record.runner}",
        f"Prompt:   {record.prompt_id}, fingerprint {record.prompt_fingerprint}",
        f"Tools:    fingerprint {record.tools_fingerprint}",
        f"Code:     {record.code_version}",
        f"Prices:   {record.price_version or 'none'}",
    ]


def _step_lines(number: int, step: Step) -> list[str]:
    tokens = (
        f"{step.input_tokens} in, {step.output_tokens} out"
        if step.input_tokens is not None
        else "tokens not reported"
    )
    finish = f", {step.finish_reason}" if step.finish_reason else ""
    lines = [f"Step {number}  {step.duration_seconds:.1f} s, {tokens}{finish}"]
    if step.text:
        lines.append(f"  says: {step.text}")
    for call in step.tool_calls:
        lines.append(f"  {call.name} {_compact(call.args)}")
        lines.append(f"    -> {_shorten(call.result)}")
    if not step.tool_calls:
        lines.append("  (no tool call: the reminder was sent)")
    lines.append("")
    return lines


def _compact(args: Mapping[str, Any]) -> str:
    # `default=str` writes values JSON can't hold (a Decimal, say) as text instead of failing.
    return json.dumps(dict(args), ensure_ascii=False, default=str)


def _shorten(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return f"{text[:MAX_RESULT_CHARS]}... ({len(text) - MAX_RESULT_CHARS} more characters)"

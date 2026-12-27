"""The workflow shopper: code fixes the order of the steps, and the model only plans and decides.

Where the agent (`agent.py`) lets the model choose every tool call, the workflow runs the same
steps every time: plan the search (one model call), search and read listings (code), then pick
(one model call). It is cheaper and predictable, but can't adapt, for example by searching again
with other words. The swarm runs both on the same feed to measure what each one loses (design
decision 8).

The steps form a LangGraph graph: each step is a node, a function that reads the run's state and
returns the keys it changes, and the edges fix their order:

    plan -> search -> read -> decide -> (a rejected pick: decide once more)

Its run leaves the same record, trace and log lines as an agent run, with runner `workflow`. The
tool calls that code makes in the search and read steps are recorded under the plan step, since the
plan decided them.

Libraries:
- `langgraph` builds and runs the graph (`StateGraph`, design decision 8).
- `langchain-core`'s `@tool` turns a function into a tool the model can call, with a JSON schema
  built from its arguments.
"""

import json
import operator
import re
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import count
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.tools import BaseTool, StructuredTool, tool

# langgraph's types reach pyright only partly: see `_graph`.
from langgraph.graph import END, START, StateGraph  # pyright: ignore[reportMissingTypeStubs]
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.config.model_ref import ModelRef
from feedgap.gateway.budget import BudgetReached
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import ChatCall, Gateway
from feedgap.pricing.prices import ModelPrice, PriceFile
from feedgap.prompts.loader import Prompt, PromptError
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.rerank import Reranker
from feedgap.shop.agent import (
    PERSONA_HEADING,
    RunRecord,
    Step,
    ToolCallRecord,
    accepted_pick,
    final_outcome,
    is_error_result,
    run_tool,
    step_of,
    utc_now,
)
from feedgap.shop.agent_tools import shopper_tools
from feedgap.shop.filters import Filter, filter_problem
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick
from feedgap.shop.run_context import RunContext
from feedgap.shop.run_telemetry import ModelCallTelemetry, NoTelemetry, RunTelemetry, Telemetry
from feedgap.shop.tools import ToolResult, describe_validation, list_fields
from feedgap.shop.view import FeedView
from feedgap.telemetry.code_version import code_version as current_code_version
from feedgap.telemetry.fingerprints import prompt_fingerprint, tools_chars, tools_fingerprint

WORKFLOW_PROMPT_ID = "workflow/v1"

# The most products the read step reads. Filter matches come first, then text matches.
MAX_CANDIDATES = 5

# A filter search that finds fewer products than this is topped up with a text search.
TEXT_SEARCH_BELOW = 3

# How many picks the decide step may make: the first, and one more after a rejection.
MAX_PICKS = 2

# The most model calls a workflow run makes: the plan, then each pick. Its fixed step limit.
WORKFLOW_MAX_CALLS = 1 + MAX_PICKS

# The headings that split the workflow prompt, in the order the steps use them.
_SECTIONS = ("Plan", "Decide")
# `re.MULTILINE` makes `^` match at the start of every line, not only the first.
_HEADING = re.compile(r"^## (?P<name>.+)$", re.MULTILINE)


def workflow_sections(prompt: Prompt) -> tuple[str, str]:
    """The plan and decide system texts: each section, after the text before the first heading.

    The opening text is shared, so both steps describe the shopper the same way. Raises
    `PromptError` naming any section the prompt lacks.
    """
    headings = list(_HEADING.finditer(prompt.text))
    opening = prompt.text[: headings[0].start()].strip() if headings else prompt.text.strip()
    sections: dict[str, str] = {}
    # `zip(headings, headings[1:] + [None])` pairs each heading with the next one, or None for
    # the last, so each section runs up to the next heading or the end of the text.
    for heading, following in zip(headings, [*headings[1:], None], strict=True):
        end = following.start() if following else len(prompt.text)
        sections[heading["name"].strip()] = prompt.text[heading.end() : end].strip()
    missing = [name for name in _SECTIONS if not sections.get(name)]
    if missing:
        listed = ", ".join(f"'## {name}'" for name in missing)
        raise PromptError(f"Prompt {prompt.id!r} has no {listed} section.")
    plan, decide = (f"{opening}\n\n{sections[name]}".strip() for name in _SECTIONS)
    return plan, decide


class SearchPlan(BaseModel):
    """The plan step's answer: where to search, the filters, and words for a text search."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str = Field(description="The product category, such as 'dishwasher'.")
    filters: tuple[Filter, ...] = Field(
        default=(),
        description="One filter for each requirement with a number, such as width at most 45 cm.",
    )
    words: str = Field(
        min_length=1, description="A few words from the request, such as 'slim quiet'."
    )


def plan_problem(plan: SearchPlan, view: FeedView) -> str | None:
    """Why `plan` can't be searched in `view`, or None when it can.

    The checks are the ones `search_products` makes, so an accepted plan never fails there.
    """
    pack = view.packs.get(plan.category)
    if pack is None:
        return f"Unknown category {plan.category!r}. Known: {', '.join(sorted(view.packs))}."
    for index, condition in enumerate(plan.filters, start=1):
        problem = filter_problem(condition, pack)
        if problem is not None:
            return f"Filter {index}: {problem}"
    return None


def make_plan_tool(view: FeedView) -> BaseTool:
    """The plan step's one tool. Its result says whether the plan can be searched in `view`."""

    # `args_schema=SearchPlan` makes the plan's fields, with their descriptions, the arguments.
    @tool("make_plan", args_schema=SearchPlan)
    def make_plan(category: str, words: str, filters: tuple[Filter, ...] = ()) -> str:
        """Plan the search: the category, a filter for each requirement, and search words."""
        problem = plan_problem(SearchPlan(category=category, filters=filters, words=words), view)
        return _text({"error": problem} if problem else {"accepted": True})

    # A plan that doesn't match the schema is an error result too, as for the agent's tools.
    return make_plan.model_copy(update={"handle_validation_error": _invalid})


def _text(result: ToolResult) -> str:
    return json.dumps(result, ensure_ascii=False)


def _invalid(error: ValidationError) -> str:
    return _text({"error": f"Invalid arguments: {describe_validation(error)}."})


class WorkflowState(TypedDict):
    """What the run knows so far. Each node returns only the keys it changes.

    `records` and `steps` have a reducer, `operator.add`, so a node's update is added to the
    list instead of replacing it. `plan_step` is the plan's model call, waiting for the tool calls
    the search and read steps make on its behalf. `decide_messages` is the decide step's
    conversation so far, and `rejected` how many of its picks were rejected.
    """

    plan: SearchPlan | None
    plan_accepted: bool
    plan_step: Step | None
    records: Annotated[list[ToolCallRecord], operator.add]
    candidates: list[str]
    listings: list[str]
    steps: Annotated[list[Step], operator.add]
    pick: Pick | None
    decide_messages: list[BaseMessage]
    rejected: int
    error: str | None
    budget_stop: str | None


# A node's update: some of the state's keys and their new values.
Update = dict[str, Any]


def run_workflow(
    model: BaseChatModel,
    model_ref: ModelRef,
    prompt: Prompt,
    mission: Mission,
    view: FeedView,
    *,
    prices: PriceFile | None = None,
    clock: Callable[[], datetime] = utc_now,
    timer: Callable[[], float] = time.perf_counter,
    code_version: Callable[[], str] = current_code_version,
    telemetry: Telemetry | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    persona: Prompt | None = None,
    gateway: Gateway | None = None,
    batch_id: str | None = None,
    repeat: int | None = None,
    raise_on: tuple[type[Exception], ...] = (),
    reasoning_effort: str | None = None,
) -> RunRecord:
    """Run the workflow shopper on `mission` and return the record of the run.

    The arguments mean what they mean for `run_shopper`, which has the same signature apart from
    the step limit: the workflow's steps are fixed, so its record holds `WORKFLOW_MAX_CALLS`.
    """
    run_id = str(uuid.uuid4())
    started_at = clock()
    plan_text, decide_text = workflow_sections(prompt)
    shopper = shopper_tools(view, mission, embedder, reranker)
    planner = make_plan_tool(view)
    tools = {t.name: t for t in (*shopper, planner)}
    submit = tools["submit_pick"]
    context = RunContext(
        runner="workflow",
        persona_id=persona.id if persona else None,
        batch_id=batch_id,
        repeat=repeat,
        merchant_id=view.merchant_id,
        reasoning_effort=reasoning_effort,
        max_steps=WORKFLOW_MAX_CALLS,
    )
    reporter = telemetry or NoTelemetry()
    with reporter.run(run_id, mission, prompt, model_ref, context) as run_telemetry:
        steps = _Steps(
            run_id=run_id,
            mission=mission,
            view=view,
            tools=tools,
            plan_system=_with_persona(plan_text, persona),
            decide_system=_with_persona(decide_text, persona),
            # `tool_choice` makes the model call this tool, so each step gets its one answer.
            plan_model=model.bind_tools([planner], tool_choice=planner.name),
            decide_model=model.bind_tools([submit], tool_choice=submit.name),
            plan_context=_call_context(run_id, model_ref, planner, context),
            decide_context=_call_context(run_id, model_ref, submit, context),
            gateway=gateway or Gateway(),
            price=prices.price_for(model_ref.provider, model_ref.model_id) if prices else None,
            run_telemetry=run_telemetry,
            clock=clock,
            timer=timer,
            raise_on=raise_on,
        )
        final = _graph(steps).invoke(_initial_state())
        record = RunRecord(
            run_id=run_id,
            trace_id=run_telemetry.trace_id,
            mission_id=mission.id,
            provider=model_ref.provider,
            model=model_ref.model_id,
            prompt_id=prompt.id,
            prompt_fingerprint=prompt_fingerprint(prompt.text),
            # The schemas the model is sent: `make_plan` in one step, `submit_pick` in the other.
            tools_fingerprint=tools_fingerprint((planner, submit)),
            code_version=code_version(),
            price_version=prices.version if prices else None,
            started_at=started_at,
            outcome=final_outcome(
                final["pick"], error=final["error"], budget_stop=final["budget_stop"]
            ),
            pick=final["pick"],
            error=final["error"] or final["budget_stop"],
            steps=tuple(final["steps"]),
            runner=context.runner,
            persona_id=context.persona_id,
            persona_fingerprint=prompt_fingerprint(persona.text) if persona else None,
            batch_id=context.batch_id,
            repeat=context.repeat,
            merchant_id=context.merchant_id,
            feed_fingerprint=view.fingerprint,
            reasoning_effort=context.reasoning_effort,
            max_steps=context.max_steps,
        )
        run_telemetry.finished(record)
    return record


def _graph(steps: "_Steps") -> Any:
    """The compiled graph: plan, then search, read and decide, unless the plan call stopped.

    langgraph's own signatures leave some generic types unresolved (its cache and checkpointer
    parameters), so pyright's strict mode can't fully type `add_node` and `compile`. The ignores
    below cover only that; the nodes themselves are fully typed methods.
    """
    graph = StateGraph(WorkflowState)
    graph.add_node("plan", steps.plan)  # pyright: ignore[reportUnknownMemberType]
    graph.add_node("search", steps.search)  # pyright: ignore[reportUnknownMemberType]
    graph.add_node("read", steps.read)  # pyright: ignore[reportUnknownMemberType]
    graph.add_node("decide", steps.decide)  # pyright: ignore[reportUnknownMemberType]
    graph.add_edge(START, "plan")
    # A plan call that failed or met the budget cap ends the run: there is nothing to search.
    graph.add_conditional_edges("plan", _after_plan, {"search": "search", END: END})
    graph.add_edge("search", "read")
    graph.add_edge("read", "decide")
    # The check: a rejected pick goes back to decide, with the reason, once.
    graph.add_conditional_edges("decide", _check, {"decide": "decide", END: END})
    return graph.compile()  # pyright: ignore[reportUnknownMemberType]


def _after_plan(state: WorkflowState) -> str:
    return END if state["error"] or state["budget_stop"] else "search"


def _check(state: WorkflowState) -> str:
    """After a decide call: end on a pick, a stop or a second rejection; else decide again."""
    if state["pick"] is not None or state["error"] or state["budget_stop"]:
        return END
    return "decide" if state["rejected"] < MAX_PICKS else END


def _initial_state() -> WorkflowState:
    return {
        "plan": None,
        "plan_accepted": False,
        "plan_step": None,
        "records": [],
        "candidates": [],
        "listings": [],
        "steps": [],
        "pick": None,
        "decide_messages": [],
        "rejected": 0,
        "error": None,
        "budget_stop": None,
    }


@dataclass(frozen=True)
class _Reply:
    """A model call that got a reply: the reply, its step (without tool calls) and its telemetry."""

    reply: AIMessage
    step: Step
    telemetry: ModelCallTelemetry


@dataclass(frozen=True)
class _Stopped:
    """A model call that ended the run: an error, or the budget cap."""

    error: str | None = None
    budget_stop: str | None = None

    def update(self) -> Update:
        return {"error": self.error, "budget_stop": self.budget_stop}


@dataclass
class _Steps:
    """The graph's nodes, as methods, with what every step needs from the run.

    The state holds what the steps found; this holds what stays fixed for the run, such as the
    tools and the gateway. It also keeps the plan call's telemetry, so the search and read steps'
    tool calls appear under the plan step in the trace.
    """

    run_id: str
    mission: Mission
    view: FeedView
    tools: Mapping[str, BaseTool]
    plan_system: str
    decide_system: str
    plan_model: ChatCall
    decide_model: ChatCall
    plan_context: CallContext
    decide_context: CallContext
    gateway: Gateway
    price: ModelPrice | None
    run_telemetry: RunTelemetry
    clock: Callable[[], datetime]
    timer: Callable[[], float]
    raise_on: tuple[type[Exception], ...]
    plan_telemetry: ModelCallTelemetry | None = None
    # `count(1)` gives 1, 2, 3, ...: an ID for each tool call that code makes.
    call_ids: "count[int]" = field(default_factory=lambda: count(1))

    def plan(self, state: WorkflowState) -> Update:
        """Ask the model for a plan, and check it with `make_plan`."""
        messages: list[BaseMessage] = [
            SystemMessage(content=self.plan_system),
            HumanMessage(content=_plan_request(self.mission, self.view)),
        ]
        called = self._call(1, self.plan_model, messages, self.plan_context)
        if isinstance(called, _Stopped):
            return called.update()
        self.plan_telemetry = called.telemetry
        records = [
            run_tool(self.tools, call, called.telemetry)[1] for call in called.reply.tool_calls
        ]
        plan, accepted = _plan_of(called.reply.tool_calls, records)
        return {
            "plan": plan,
            "plan_accepted": accepted,
            "plan_step": called.step,
            "records": records,
        }

    def search(self, state: WorkflowState) -> Update:
        """Search with the plan's filters, then with its words if the filters found few products."""
        plan = state["plan"]
        records: list[ToolCallRecord] = []
        candidates: list[str] = []
        if plan is not None and state["plan_accepted"] and plan.filters:
            filters = [condition.model_dump(mode="json") for condition in plan.filters]
            args = {"category": plan.category, "filters": filters, "limit": MAX_CANDIDATES}
            records.append(self._code_call("search_products", args))
            candidates = _product_ids(records[-1].result)
        if len(candidates) < TEXT_SEARCH_BELOW:
            words = plan.words if plan is not None else self.mission.request
            args: dict[str, Any] = {"query": words, "limit": MAX_CANDIDATES}
            if plan is not None and plan.category in self.view.packs:
                args["category"] = plan.category
            records.append(self._code_call("search_text", args))
            found = _product_ids(records[-1].result)
            candidates += [product_id for product_id in found if product_id not in candidates]
        return {"records": records, "candidates": candidates[:MAX_CANDIDATES]}

    def read(self, state: WorkflowState) -> Update:
        """Read each candidate's listing, and finish the plan step with every call made for it."""
        records = [
            self._code_call("get_product", {"product_id": product_id})
            for product_id in state["candidates"]
        ]
        plan_step = state["plan_step"]
        assert plan_step is not None  # The graph reaches `read` only after a plan call replied.
        finished = replace(plan_step, tool_calls=tuple(state["records"] + records))
        return {
            "records": records,
            "listings": [record.result for record in records],
            "steps": [finished],
        }

    def decide(self, state: WorkflowState) -> Update:
        """Ask for a pick; keep it if `submit_pick` accepts it and it names a candidate.

        A rejected pick and the reason go into the conversation, so a retry sees both.
        """
        messages = state["decide_messages"] or [
            SystemMessage(content=self.decide_system),
            HumanMessage(content=_decide_request(self.mission, state["listings"])),
        ]
        step_number = len(state["steps"]) + 1
        called = self._call(step_number, self.decide_model, messages, self.decide_context)
        if isinstance(called, _Stopped):
            return called.update()
        tools = {**self.tools, "submit_pick": _candidate_pick(self.tools, state["candidates"])}
        requested = called.reply.tool_calls
        calls = tuple(run_tool(tools, call, called.telemetry) for call in requested)
        step = replace(called.step, tool_calls=tuple(record for _, record in calls))
        pick = accepted_pick(requested, calls)
        return {
            "steps": [step],
            "pick": pick,
            "decide_messages": [*messages, called.reply, *(message for message, _ in calls)],
            "rejected": state["rejected"] + (0 if pick else 1),
        }

    def _call(
        self,
        step_number: int,
        model: ChatCall,
        messages: Sequence[BaseMessage],
        context: CallContext,
    ) -> _Reply | _Stopped:
        """One model call through the gateway, handled as the agent handles its calls."""
        started = self.clock()
        before = self.timer()
        try:
            # Checked before the model-call span opens: a call that isn't made has no span.
            self.gateway.check_budget(messages, context, self.price)
        except BudgetReached as exc:
            self.run_telemetry.budget_reached(step_number, exc.spent, exc.cap, exc.most_next_call)
            return _Stopped(budget_stop=str(exc))
        with self.run_telemetry.model_call(step_number, tuple(messages)) as call_telemetry:
            try:
                result = self.gateway.call(
                    model, messages, context, self.price, observer=call_telemetry
                )
            except BudgetReached as exc:
                self.run_telemetry.budget_reached(
                    step_number, exc.spent, exc.cap, exc.most_next_call
                )
                return _Stopped(budget_stop=str(exc))
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                call_telemetry.failed(error)
                if isinstance(exc, self.raise_on):
                    raise
                return _Stopped(error=error)
            step = step_of(result, started, self.timer() - before)
            call_telemetry.replied(result.reply, step)
        return _Reply(reply=result.reply, step=step, telemetry=call_telemetry)

    def _code_call(self, name: str, args: dict[str, Any]) -> ToolCallRecord:
        """A tool call that code makes for the plan, recorded and traced under the plan step."""
        assert self.plan_telemetry is not None  # Set by the plan step, which always runs first.
        call = ToolCall(
            name=name, args=args, id=f"workflow-{next(self.call_ids)}", type="tool_call"
        )
        return run_tool(self.tools, call, self.plan_telemetry)[1]


def _candidate_pick(tools: Mapping[str, BaseTool], candidates: Sequence[str]) -> BaseTool:
    """`submit_pick` with one more rule: a pick must name one of the candidates, or no product.

    The decide step saw only the candidates' listings, so a pick of any other product is a guess.
    The tool keeps `submit_pick`'s name, description and schema, so the model sees the same tool.
    """
    submit = tools["submit_pick"]

    def pick_a_candidate(
        reasons: str,
        product_id: str | None = None,
        confirmed: tuple[str, ...] = (),
        unconfirmed: tuple[str, ...] = (),
    ) -> str:
        args = {
            "reasons": reasons,
            "product_id": product_id,
            "confirmed": confirmed,
            "unconfirmed": unconfirmed,
        }
        # The agent's rules first: a product in the catalog and the mission's category.
        result = str(submit.invoke(args))
        if product_id is None or product_id in candidates or is_error_result(result):
            return result
        listed = ", ".join(candidates) or "none"
        error = f"{product_id!r} is not one of the candidates you were given: {listed}."
        return _text({"error": error})

    # `StructuredTool.from_function` makes a tool from a plain function, here with the schema
    # and description of the tool it wraps.
    checked = StructuredTool.from_function(
        func=pick_a_candidate,
        name=submit.name,
        description=submit.description,
        args_schema=submit.args_schema,
    )
    return checked.model_copy(update={"handle_validation_error": _invalid})


def _plan_of(
    requested: list[ToolCall], records: list[ToolCallRecord]
) -> tuple[SearchPlan | None, bool]:
    """The plan the model asked for, if its arguments make one, and whether `make_plan` accepted it.

    A rejected plan is still returned when its arguments are valid, so its words can be searched.
    """
    for call, record in zip(requested, records, strict=True):
        if call["name"] != "make_plan":
            continue
        try:
            plan = SearchPlan.model_validate(call["args"])
        except ValidationError:
            return None, False
        return plan, json.loads(record.result).get("accepted") is True
    return None, False


def _product_ids(result: str) -> list[str]:
    """The product IDs in a search result, in its order; none for an error result."""
    parsed = json.loads(result)
    return [str(product["product_id"]) for product in parsed.get("products", [])]


def _plan_request(mission: Mission, view: FeedView) -> str:
    """The plan step's message: the request, then each category's fields as `list_fields` gives."""
    fields = "\n".join(
        json.dumps(list_fields(view, category), ensure_ascii=False)
        for category in sorted(view.packs)
    )
    return (
        f"Customer request: {mission.request}\n\nFields you can search on, by category:\n{fields}"
    )


def _decide_request(mission: Mission, listings: Sequence[str]) -> str:
    """The decide step's message: the request, then each candidate's listing."""
    if not listings:
        found = "The search found no candidate products."
    else:
        found = f"Candidates ({len(listings)}):\n" + "\n".join(listings)
    return f"Customer request: {mission.request}\n\n{found}"


def _with_persona(text: str, persona: Prompt | None) -> str:
    """A step's system text, with the persona's under its heading, as the agent adds it."""
    if persona is None:
        return text
    return f"{text}\n\n{PERSONA_HEADING}\n\n{persona.text}"


def _call_context(
    run_id: str, model_ref: ModelRef, bound: BaseTool, run: RunContext
) -> CallContext:
    """The gateway's context for a step that binds the one tool `bound`."""
    return CallContext(
        run_id=run_id,
        model=model_ref,
        tools_fingerprint=tools_fingerprint((bound,)),
        tools_chars=tools_chars((bound,)),
        run=run,
        reasoning_effort=run.reasoning_effort,
    )

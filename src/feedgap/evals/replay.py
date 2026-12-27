"""Run the chosen setup's eval set again, one run at a time, through a given gateway.

`feedgap evals record` runs it with the response cache as the source of replies, to write the
recordings; `feedgap evals gate` runs it with the recordings, in CI. Neither needs a real model:
both pass `PlaceholderChatModel`, which fails loudly if anything ever calls it. So no API key is
read and no network is needed.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult

from feedgap.catalog.product import Product
from feedgap.config.model_ref import parse_model_ref
from feedgap.evals.chosen import ChosenSetup
from feedgap.gateway.gateway import Gateway
from feedgap.packs.pack import CategoryPack
from feedgap.personas.loader import load_persona
from feedgap.pricing.prices import PriceFile
from feedgap.prompts.loader import load_prompt
from feedgap.retrieval.embeddings import Embedder
from feedgap.retrieval.rerank import Reranker
from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.missions import Mission
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import run_workflow
from feedgap.swarm.plan import Cell


class PlaceholderChatModel(BaseChatModel):
    """A chat model for replay that must never be called: every reply comes from the gateway's
    recordings. Building it reads no API key, unlike a real client."""

    @property
    def _llm_type(self) -> str:
        return "replay-placeholder"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "PlaceholderChatModel":
        # The real client sends the tools' schemas with every call; replay sends nothing.
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError("Replay called the model: every reply must come from the recordings.")


def eval_cells(chosen: ChosenSetup) -> tuple[Cell, ...]:
    """The chosen setup's cells: its eval set's personas × missions × repeats."""
    eval_set = chosen.eval_set
    setup = chosen.setup
    return tuple(
        Cell(persona, mission, repeat, setup.runner, setup.effort, setup.max_steps)
        for persona in eval_set.personas
        for mission in eval_set.missions
        for repeat in range(1, eval_set.repeats + 1)
    )


def cell_label(cell: Cell) -> str:
    """A cell as messages name it, such as `careful/v1 × slim-quiet-dishwasher (repeat 1)`."""
    return f"{cell.persona_id or 'no persona'} × {cell.mission_id} (repeat {cell.repeat})"


@dataclass(frozen=True)
class EvalFeed:
    """What every run reads: the clean feed's products, the category packs, the missions and
    today's prices."""

    products: tuple[Product, ...]
    packs: Mapping[str, CategoryPack]
    missions: Mapping[str, Mission]
    prices: PriceFile


def run_eval_set(
    chosen: ChosenSetup,
    feed: EvalFeed,
    gateway: Gateway,
    model: BaseChatModel,
    *,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    keep_going: Callable[[Sequence[RunRecord]], bool] | None = None,
) -> tuple[tuple[Cell, RunRecord], ...]:
    """Run each cell of the chosen setup in turn and return it with its record. `keep_going` is
    asked after each run, with the runs so far, whether to run the next: a live recording stops
    at its cap. Nothing is saved to the run store."""
    setup = chosen.setup
    model_ref = parse_model_ref(setup.model, "the chosen setup's model")
    prompt = load_prompt(setup.prompt_id)
    personas = {p: load_persona(p) for p in chosen.eval_set.personas if p is not None}
    done: list[tuple[Cell, RunRecord]] = []
    for cell in eval_cells(chosen):
        view = FeedView.of(feed.products, feed.packs)
        common: dict[str, Any] = {
            "prices": feed.prices,
            "embedder": embedder,
            "reranker": reranker,
            "persona": personas[cell.persona_id] if cell.persona_id else None,
            "gateway": gateway,
            "batch_id": chosen.batch_id,
            "repeat": cell.repeat,
            "reasoning_effort": cell.effort,
        }
        mission = feed.missions[cell.mission_id]
        if cell.runner == "workflow":
            record = run_workflow(model, model_ref, prompt, mission, view, **common)
        else:
            record = run_shopper(
                model, model_ref, prompt, mission, view, max_steps=cell.max_steps, **common
            )
        done.append((cell, record))
        if keep_going and not keep_going([run for _, run in done]):
            break
    return tuple(done)

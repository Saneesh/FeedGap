"""A small LangGraph graph built as the docs show, to check the installed API before using it.

LangGraph builds a workflow as a graph: nodes are functions that read the state and return a partial
update, and edges say which node runs next (design decision 8). This test uses only the names the
workflow shopper uses: `StateGraph`, `add_node`, `add_edge`, `add_conditional_edges`, `START`,
`END`, `compile` and `invoke`.
"""

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph


class State(TypedDict):
    text: str
    # `Annotated[..., operator.add]` gives the key a reducer: a node's update is added to the
    # list instead of replacing it, so every node's entry is kept.
    visited: Annotated[list[str], operator.add]


def node_a(state: State) -> dict[str, object]:
    return {"text": state["text"] + "a", "visited": ["a"]}


def node_b(state: State) -> dict[str, object]:
    return {"text": state["text"] + "b", "visited": ["b"]}


def node_c(state: State) -> dict[str, object]:
    return {"text": state["text"] + "c", "visited": ["c"]}


def after_b(state: State) -> str:
    """Route back to `b` until the text is long enough, then on to `c`."""
    return "b" if len(state["text"]) < 3 else "c"


def test_a_three_node_graph_runs_its_nodes_in_order_and_returns_the_final_state() -> None:
    graph = StateGraph(State)
    graph.add_node("a", node_a)
    graph.add_node("b", node_b)
    graph.add_node("c", node_c)
    graph.add_edge(START, "a")
    graph.add_edge("a", "b")
    graph.add_conditional_edges("b", after_b, {"b": "b", "c": "c"})
    graph.add_edge("c", END)

    final = graph.compile().invoke({"text": "", "visited": []})

    # `b` runs twice: after the first time the text is "ab", shorter than 3.
    assert final == {"text": "abbc", "visited": ["a", "b", "b", "c"]}

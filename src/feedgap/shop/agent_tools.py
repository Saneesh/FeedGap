"""The shopper's tools as the model sees them: LangChain tools over one feed and one mission.

langchain-core's `@tool` decorator turns a Python function into a tool a chat model can call. The
function's name becomes the tool's name, its docstring the description the model reads, and its
parameters (or `args_schema`) the JSON schema of the arguments. The model never runs code: it
replies asking for a call, and the agent loop runs the tool and sends the result back.

Every result is JSON text. Arguments the schema rejects come back as `{"error": "..."}` too, so the
model can correct itself instead of the run crashing.
"""

import json

from langchain_core.tools import BaseTool, tool
from pydantic import ValidationError

from feedgap.retrieval.embeddings import Embedder, EmbeddingIndex
from feedgap.retrieval.rerank import Reranker
from feedgap.retrieval.text_search import TextSearch
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission
from feedgap.shop.pick import Pick, pick_problem
from feedgap.shop.tools import (
    ToolResult,
    describe_validation,
    get_product,
    list_fields,
    search_products,
    search_text,
)
from feedgap.shop.view import FeedView


def shopper_tools(
    view: FeedView,
    mission: Mission,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
) -> tuple[BaseTool, ...]:
    """The five shopper tools, bound to `view` and, for `submit_pick`, to `mission`.

    With an `embedder`, every listing is embedded once here and `search_text` is hybrid; with a
    `reranker`, its top results are rescored.
    """
    embeddings = EmbeddingIndex.build(view.products.values(), embedder) if embedder else None
    text_search = TextSearch(view.index, embeddings, reranker)

    # The functions below are defined inside `shopper_tools`, so each one can use `view` and
    # `mission` (a "closure"). The model only supplies the arguments in the signature.
    # `parse_docstring=True` reads the `Args:` section into a description for each argument.

    @tool("list_fields", parse_docstring=True)
    def list_fields_tool(category: str) -> str:
        """List the fields you can search a category on, with each field's unit and typical range.

        Use it before searching, so your filters name real fields and units.

        Args:
            category: The product category, such as 'dishwasher'.
        """
        return _text(list_fields(view, category))

    @tool("search_products", parse_docstring=True)
    def search_products_tool(category: str, filters: list[Filter], limit: int = 10) -> str:
        """Find the products of a category whose listed attributes meet every filter.

        It searches structured attributes only, not titles or descriptions. Results are sorted by
        product ID; `matched` says how many products met the filters in total.

        Args:
            category: The product category, such as 'dishwasher'.
            filters: Conditions every result must meet, such as width at most 45 cm.
            limit: The most products to return, from 1 to 25.
        """
        return _text(search_products(view, category, filters, limit))

    @tool("search_text", parse_docstring=True)
    def search_text_tool(query: str, category: str | None = None, limit: int = 10) -> str:
        """Rank products by how well their listing text matches your words, best match first.

        It reads titles, bullet points and descriptions, not structured attributes, so it can find
        a product whose attributes leave a fact out. Read a listing to confirm each requirement.

        Args:
            query: Words to look for, such as 'quiet slim dishwasher'.
            category: The product category, such as 'dishwasher'. Leave it out to search all.
            limit: The most products to return, from 1 to 25.
        """
        return _text(search_text(view, query, category, text_search, limit=limit))

    @tool("get_product", parse_docstring=True)
    def get_product_tool(product_id: str) -> str:
        """Read one product's full listing: title, bullet points, description and attributes.

        Images are counted but can't be viewed.

        Args:
            product_id: The product's ID, such as 'DW-001'.
        """
        return _text(get_product(view, product_id))

    # `args_schema=Pick` makes the pick's fields, with their descriptions, the tool's arguments.
    @tool("submit_pick", args_schema=Pick)
    def submit_pick_tool(
        reasons: str,
        product_id: str | None = None,
        confirmed: tuple[str, ...] = (),
        unconfirmed: tuple[str, ...] = (),
    ) -> str:
        """Submit your final answer and end your work.

        Give the product that meets every requirement, with the requirements its listing confirms,
        or no product if none is confirmed to meet them all, with the requirements you could not
        confirm. A product that isn't in the catalog or the customer's category is rejected.
        """
        pick = Pick(
            product_id=product_id, confirmed=confirmed, unconfirmed=unconfirmed, reasons=reasons
        )
        problem = pick_problem(pick, mission, view.products)
        return _text({"error": problem} if problem else {"accepted": True})

    tools = (
        list_fields_tool,
        search_products_tool,
        search_text_tool,
        get_product_tool,
        submit_pick_tool,
    )
    # `model_copy(update=...)` returns a changed copy; the tools are pydantic models.
    return tuple(t.model_copy(update={"handle_validation_error": _invalid}) for t in tools)


def _text(result: ToolResult) -> str:
    return json.dumps(result, ensure_ascii=False)


def _invalid(error: ValidationError) -> str:
    # pydantic v1 errors are typed here too, but every schema in FeedGap is pydantic v2.
    return _text({"error": f"Invalid arguments: {describe_validation(error)}."})

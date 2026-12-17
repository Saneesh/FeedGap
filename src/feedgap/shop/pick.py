"""The shopper's final answer: the product it recommends, or none, and why.

`Pick` also defines the arguments of the `submit_pick` tool: LangChain turns its fields and their
descriptions into the JSON schema the model sees, so the descriptions are written for the model.
"""

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from feedgap.catalog.product import Product
from feedgap.shop.missions import Mission


class Pick(BaseModel):
    """The product that meets every requirement, or no product when none is confirmed to."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # `Field(...)` adds rules and a description to a field; `default=None` makes it optional.
    product_id: str | None = Field(
        default=None,
        description="The ID of the product you recommend, or null if no product meets every "
        "requirement.",
    )
    confirmed: tuple[str, ...] = Field(
        default=(),
        description="Each requirement the listing confirms, with the value it states.",
    )
    unconfirmed: tuple[str, ...] = Field(
        default=(),
        description="Each requirement no listing you read confirms.",
    )
    reasons: str = Field(min_length=1, description="Why you chose this product, or none.")


def pick_problem(pick: Pick, mission: Mission, products: Mapping[str, Product]) -> str | None:
    """Why `pick` can't be accepted for `mission`, or None when it can.

    `products` is the feed, keyed by product ID. A pick with no product is always acceptable.
    """
    if pick.product_id is None:
        return None
    product = products.get(pick.product_id)
    if product is None:
        return f"There is no product {pick.product_id!r} in the catalog."
    if product.category != mission.category:
        return (
            f"Product {pick.product_id!r} is a {product.category}, but the customer wants a "
            f"{mission.category}."
        )
    return None

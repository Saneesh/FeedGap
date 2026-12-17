"""One product as FeedGap sees it: listing text, images and structured attributes."""

from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator


class Attribute(BaseModel):
    """A structured value with its unit, such as 60 cm. Either part may be empty."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: Decimal | None = None
    unit: str | None = None

    @property
    def is_empty(self) -> bool:
        """True when the attribute holds no value."""
        return self.value is None


EMPTY = Attribute()


class Product(BaseModel):
    """A product in a merchant's feed. Never changed in place: updates return a new product."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    merchant_id: str = Field(default="demo", min_length=1)
    product_id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = ""
    bullets: tuple[str, ...] = ()
    images: tuple[str, ...] = ()
    attributes: Mapping[str, Attribute] = Field(default_factory=lambda: MappingProxyType({}))

    @field_validator("attributes", mode="after")
    @classmethod
    def _read_only(cls, attributes: Mapping[str, Attribute]) -> Mapping[str, Attribute]:
        return MappingProxyType(dict(attributes))

    @field_serializer("attributes")
    def _as_dict(self, attributes: Mapping[str, Attribute]) -> dict[str, Attribute]:
        return dict(attributes)

    def attribute(self, name: str) -> Attribute:
        """The attribute called `name`; empty when the product doesn't have it."""
        return self.attributes.get(name, EMPTY)

    def with_attribute(self, name: str, attribute: Attribute) -> "Product":
        """A copy of this product with `name` set to `attribute`."""
        attributes = {**self.attributes, name: attribute}
        return self.model_validate(self.model_dump() | {"attributes": attributes})

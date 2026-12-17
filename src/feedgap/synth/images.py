"""Spec-sheet images: the facts a merchant prints in a picture but leaves out of the feed."""

from collections.abc import Mapping
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from feedgap.packs.pack import CategoryPack
from feedgap.synth.draft import Draft, Source
from feedgap.synth.generate import Catalog
from feedgap.synth.values import quantity_text

IMAGE_SIZE = (800, 600)
_MARGIN = 48
_ROW_HEIGHT = 56
_INK = (33, 37, 41)
_RULE = (206, 212, 218)


def image_rows(draft: Draft, pack: CategoryPack) -> tuple[tuple[str, str], ...]:
    """The (label, value) rows the product's spec image shows, with true values."""
    return tuple(
        (pack.field(name).labels[0], quantity_text(pack.field(name), draft.truth[name]))
        for name in draft.states(Source.IMAGE)
    )


def render_spec_image(title: str, rows: tuple[tuple[str, str], ...]) -> Image.Image:
    """A plain white spec sheet: the product name, then a table of its specifications."""
    image = Image.new("RGB", IMAGE_SIZE, "white")
    draw = ImageDraw.Draw(image)
    draw.text((_MARGIN, _MARGIN), title, fill=_INK, font=ImageFont.load_default(size=34))
    draw.text((_MARGIN, 120), "Specifications", fill=_INK, font=ImageFont.load_default(size=26))
    font = ImageFont.load_default(size=28)
    for index, (label, value) in enumerate(rows):
        top = 180 + index * _ROW_HEIGHT
        draw.line((_MARGIN, top - 10, IMAGE_SIZE[0] - _MARGIN, top - 10), fill=_RULE, width=2)
        draw.text((_MARGIN, top), label, fill=_INK, font=font)
        draw.text((IMAGE_SIZE[0] - _MARGIN, top), value, fill=_INK, font=font, anchor="ra")
    return image


def write_spec_images(
    catalog: Catalog, packs: Mapping[str, CategoryPack], folder: Path
) -> tuple[Path, ...]:
    """Render each product's spec image to the path its image reference names, under `folder`."""
    written: list[Path] = []
    for draft, product in zip(catalog.drafts, catalog.products, strict=True):
        path = folder / product.images[0]
        path.parent.mkdir(parents=True, exist_ok=True)
        render_spec_image(draft.name, image_rows(draft, packs[draft.category])).save(path, "PNG")
        written.append(path)
    return tuple(written)

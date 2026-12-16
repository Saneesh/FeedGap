import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from feedgap.packs.pack import PackError, load_pack
from feedgap.packs.units import Kind


def field(name: str, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": name,
        "kind": "length",
        "unit": "cm",
        "min": 40,
        "max": 90,
        "labels": [name.capitalize()],
    }
    return base | overrides


def write_pack(folder: Path, fields: list[dict[str, Any]], category: str = "dishwasher") -> Path:
    path = folder / f"{category}.json"
    path.write_text(json.dumps({"category": category, "fields": fields}), encoding="utf-8")
    return path


def test_valid_pack_loads(tmp_path: Path) -> None:
    path = write_pack(tmp_path, [field("width", labels=["Width", "W"]), field("height")])

    pack = load_pack(path)

    assert pack.category == "dishwasher"
    assert [f.name for f in pack.fields] == ["width", "height"]
    width = pack.field("width")
    assert width.kind is Kind.LENGTH
    assert width.unit == "cm"
    assert (width.min, width.max) == (Decimal(40), Decimal(90))
    assert width.labels == ("Width", "W")


def test_range_upside_down_names_file_and_field(tmp_path: Path) -> None:
    path = write_pack(tmp_path, [field("width", min=90, max=40)])

    with pytest.raises(PackError, match="width") as error:
        load_pack(path)
    assert "dishwasher.json" in str(error.value)


def test_several_problems_reported_together(tmp_path: Path) -> None:
    path = write_pack(tmp_path, [field("width"), field("width"), field("depth", labels=[])])

    with pytest.raises(PackError) as error:
        load_pack(path)

    assert len(error.value.problems) == 2
    message = str(error.value)
    assert "width" in message
    assert "depth" in message


def test_unit_of_wrong_kind_is_rejected(tmp_path: Path) -> None:
    path = write_pack(tmp_path, [field("width", unit="kg")])

    with pytest.raises(PackError, match="kg"):
        load_pack(path)


def test_unknown_unit_is_rejected(tmp_path: Path) -> None:
    path = write_pack(tmp_path, [field("width", unit="furlong")])

    with pytest.raises(PackError, match="furlong"):
        load_pack(path)


def test_malformed_pack_names_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text('{"category": "dishwasher", "fields": [{"name": "width"}]}', encoding="utf-8")

    with pytest.raises(PackError, match="broken.json"):
        load_pack(path)


def test_unknown_field_name_lookup_fails(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, [field("width")]))

    with pytest.raises(KeyError, match="colour"):
        pack.field("colour")


def test_pack_is_immutable(tmp_path: Path) -> None:
    pack = load_pack(write_pack(tmp_path, [field("width")]))

    with pytest.raises(ValueError, match="frozen"):
        pack.category = "fridge"  # type: ignore[misc]

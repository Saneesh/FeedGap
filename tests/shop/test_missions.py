"""Tests for search filters and the missions loader."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from feedgap.packs.pack import CategoryPack, load_packs
from feedgap.shop.filters import Filter, filter_problem
from feedgap.shop.missions import MissionError, load_missions


@pytest.fixture
def dishwasher() -> CategoryPack:
    return load_packs()["dishwasher"]


def _filter(field: str = "width", operator: str = "max", value: str = "45", unit: str = "cm"):
    return Filter.model_validate(
        {"field": field, "operator": operator, "value": value, "unit": unit}
    )


def test_valid_filter_has_no_problem(dishwasher: CategoryPack) -> None:
    assert filter_problem(_filter(), dishwasher) is None


def test_filter_in_another_unit_of_the_same_kind_is_valid(dishwasher: CategoryPack) -> None:
    assert filter_problem(_filter(value="450", unit="mm"), dishwasher) is None


def test_filter_on_unknown_field_names_the_field(dishwasher: CategoryPack) -> None:
    problem = filter_problem(_filter(field="colour"), dishwasher)

    assert problem is not None
    assert "'colour'" in problem
    assert "width" in problem  # lists the fields that exist


def test_filter_with_unit_of_wrong_kind_names_unit_and_field(dishwasher: CategoryPack) -> None:
    problem = filter_problem(_filter(unit="kg"), dishwasher)

    assert problem is not None
    assert "'kg'" in problem
    assert "'width'" in problem


def test_filter_with_unknown_unit_names_the_unit(dishwasher: CategoryPack) -> None:
    problem = filter_problem(_filter(unit="inch"), dishwasher)

    assert problem is not None
    assert "'inch'" in problem


def test_filter_with_unknown_operator_is_rejected() -> None:
    with pytest.raises(ValidationError, match="'max', 'min' or 'equals'"):
        _filter(operator="below")


def test_filter_is_immutable() -> None:
    with pytest.raises(ValidationError):
        _filter().value = Decimal(50)  # type: ignore[misc]


def _mission(**changes: Any) -> dict[str, Any]:
    mission: dict[str, Any] = {
        "id": "narrow-dishwasher",
        "category": "dishwasher",
        "request": "I need a dishwasher no wider than 45 cm.",
        "requirements": [{"field": "width", "operator": "max", "value": 45, "unit": "cm"}],
    }
    return mission | changes


def _write(tmp_path: Path, *missions: dict[str, Any]) -> Path:
    path = tmp_path / "missions.json"
    path.write_text(json.dumps({"missions": list(missions)}), encoding="utf-8")
    return path


def test_loads_missions_by_id(tmp_path: Path) -> None:
    missions = load_missions(_write(tmp_path, _mission()))

    mission = missions["narrow-dishwasher"]
    assert mission.category == "dishwasher"
    assert mission.requirements == (_filter(value="45"),)


def test_mission_without_core_is_not_core_and_core_true_is(tmp_path: Path) -> None:
    missions = load_missions(_write(tmp_path, _mission(), _mission(id="key", core=True)))

    assert missions["narrow-dishwasher"].core is False
    assert missions["key"].core is True


def test_requirement_on_unknown_field_names_mission_and_field(tmp_path: Path) -> None:
    bad = _mission(
        requirements=[{"field": "colour", "operator": "equals", "value": 1, "unit": "pcs"}]
    )

    with pytest.raises(MissionError, match="narrow-dishwasher") as error:
        load_missions(_write(tmp_path, bad))
    assert "'colour'" in str(error.value)


def test_requirement_with_unit_of_wrong_kind_names_mission(tmp_path: Path) -> None:
    bad = _mission(requirements=[{"field": "width", "operator": "max", "value": 45, "unit": "kg"}])

    with pytest.raises(MissionError, match="narrow-dishwasher.*'kg'"):
        load_missions(_write(tmp_path, bad))


def test_requirement_with_unknown_operator_names_mission(tmp_path: Path) -> None:
    bad = _mission(
        requirements=[{"field": "width", "operator": "below", "value": 45, "unit": "cm"}]
    )

    with pytest.raises(MissionError, match="narrow-dishwasher"):
        load_missions(_write(tmp_path, bad))


def test_mission_in_unknown_category_names_the_category(tmp_path: Path) -> None:
    with pytest.raises(MissionError, match="'toaster'"):
        load_missions(_write(tmp_path, _mission(category="toaster")))


def test_mission_without_requirements_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(MissionError, match="narrow-dishwasher"):
        load_missions(_write(tmp_path, _mission(requirements=[])))


def test_duplicate_mission_ids_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(MissionError, match="narrow-dishwasher"):
        load_missions(_write(tmp_path, _mission(), _mission()))


# Moved from stage 4's query file tests: the missions file is now also the retrieval query file.


def test_missions_load_in_file_order(tmp_path: Path) -> None:
    path = _write(tmp_path, _mission(id="narrow"), _mission(id="quiet", request="a quiet one"))

    assert list(load_missions(path)) == ["narrow", "quiet"]


def test_duplicate_id_and_wrong_unit_fail_together_naming_both(tmp_path: Path) -> None:
    kg_width = [{"field": "width", "operator": "max", "value": 45, "unit": "kg"}]
    path = _write(
        tmp_path,
        _mission(id="narrow"),
        _mission(id="narrow"),
        _mission(id="heavy", requirements=kg_width),
    )

    with pytest.raises(MissionError) as raised:
        load_missions(path)

    message = str(raised.value)
    assert "'narrow' appears 2 times" in message
    assert "'heavy'" in message
    assert "'kg'" in message


def test_unknown_category_names_the_known_ones(tmp_path: Path) -> None:
    with pytest.raises(MissionError) as raised:
        load_missions(_write(tmp_path, _mission(category="toaster")))

    assert "dishwasher, refrigerator, washing_machine" in str(raised.value)


def test_malformed_json_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "missions.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(MissionError, match="missions.json"):
        load_missions(path)


def test_a_missing_file_names_the_file(tmp_path: Path) -> None:
    with pytest.raises(MissionError, match="nowhere.json"):
        load_missions(tmp_path / "nowhere.json")

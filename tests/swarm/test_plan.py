"""Tests for the batch plan: one cell per persona, mission, repeat and runner."""

from decimal import Decimal
from pathlib import Path

import pytest

from feedgap.packs.pack import load_packs
from feedgap.personas import loader
from feedgap.shop.missions import load_missions
from feedgap.swarm.plan import (
    Cell,
    Plan,
    PlanError,
    choose_missions,
    choose_personas,
    choose_runners,
    dry_run_estimate,
    follow_feed,
)

MISSIONS = load_missions(packs=load_packs())
PERSONAS = ("careful/v1", "hurried/v1", "text_first/v1")


def plan(**changes: object) -> Plan:
    values: dict[str, object] = {
        "personas": PERSONAS,
        "missions": choose_missions("core", MISSIONS),
        "repeats": 1,
        "runners": ("agent",),
        "prompt_id": "shopper/v2",
        "model": "groq:openai/gpt-oss-20b",
        "feed_fingerprint": "abc123",
    }
    values.update(changes)
    return Plan(**values)  # pyright: ignore[reportArgumentType]


def test_the_default_plan_is_18_cells() -> None:
    assert len(plan().cells()) == 3 * 6 * 1 * 1


def test_one_mission_two_repeats_both_runners_is_12_cells() -> None:
    cells = plan(
        missions=choose_missions("slim-quiet-dishwasher", MISSIONS),
        repeats=2,
        runners=choose_runners("both"),
    ).cells()

    assert len(cells) == 12
    assert Cell("careful/v1", "slim-quiet-dishwasher", 2, "workflow") in cells
    assert {cell.repeat for cell in cells} == {1, 2}


def test_all_missions_is_90_cells() -> None:
    assert len(plan(missions=choose_missions("all", MISSIONS)).cells()) == 90


def test_core_is_the_six_core_missions_in_file_order() -> None:
    core = choose_missions("core", MISSIONS)

    assert core == tuple(mission.id for mission in MISSIONS.values() if mission.core)
    assert len(core) == 6


def test_a_list_of_missions_keeps_its_order() -> None:
    chosen = choose_missions("slim-quiet-dishwasher, family-dishwasher", MISSIONS)

    assert chosen == ("slim-quiet-dishwasher", "family-dishwasher")


def test_an_unknown_mission_is_named() -> None:
    with pytest.raises(PlanError, match="no-such-mission"):
        choose_missions("slim-quiet-dishwasher,no-such-mission", MISSIONS)


def test_an_unknown_persona_is_named_with_the_known_ones() -> None:
    with pytest.raises(PlanError, match=r"grumpy/v1.*careful/v1"):
        choose_personas("careful/v1,grumpy/v1", PERSONAS)


def test_no_persona_option_means_every_persona() -> None:
    assert choose_personas(None, PERSONAS) == PERSONAS


def test_without_personas_the_cells_have_none() -> None:
    assert choose_personas(None, ()) == (None,)


def test_an_unknown_runner_is_named() -> None:
    with pytest.raises(PlanError, match="robot"):
        choose_runners("robot")


def test_a_fourth_persona_folder_makes_24_cells_with_no_code_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("careful", "hurried", "text_first", "bargain_hunter"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "v1.md").write_text(f"prompt: {name}/v1\n\nShop {name}.\n")
    monkeypatch.setattr(loader, "shipped_personas_folder", lambda: tmp_path)

    personas = choose_personas(None, loader.persona_ids())

    assert len(plan(personas=personas).cells()) == 24


def test_a_plan_survives_the_store_as_json() -> None:
    original = plan(personas=(None, "careful/v1"), repeats=3, runners=("agent", "workflow"))

    assert Plan.from_mapping(original.to_mapping()) == original


def test_the_estimate_uses_the_mean_of_stored_runs() -> None:
    estimate = dry_run_estimate(
        18, stored_costs=[Decimal("0.0010"), Decimal("0.0014")], run_cap=Decimal("0.02")
    )

    assert estimate.total == Decimal("0.0216")
    assert estimate.from_stored_runs == 2


def test_without_stored_runs_the_estimate_is_the_run_cap_per_cell() -> None:
    estimate = dry_run_estimate(18, stored_costs=[], run_cap=Decimal("0.02"))

    assert estimate.total == Decimal("0.36")
    assert estimate.from_stored_runs == 0


def test_an_unpriced_model_has_no_estimate() -> None:
    estimate = dry_run_estimate(18, stored_costs=[], run_cap=None)

    assert estimate.total is None


DISHWASHERS_ONLY = frozenset({"dishwasher"})
EVERY_CATEGORY = frozenset({"dishwasher", "refrigerator", "washing_machine"})


def test_core_on_a_dishwasher_feed_keeps_the_dishwasher_missions_and_lists_the_rest() -> None:
    chosen = follow_feed(choose_missions("core", MISSIONS), MISSIONS, DISHWASHERS_ONLY, named=False)

    assert chosen.kept == ("slim-quiet-dishwasher", "family-dishwasher")
    assert len(chosen.skipped) == 4
    assert {MISSIONS[mission].category for mission in chosen.skipped} == {
        "refrigerator",
        "washing_machine",
    }


def test_all_on_a_dishwasher_feed_keeps_the_ten_dishwasher_missions() -> None:
    chosen = follow_feed(choose_missions("all", MISSIONS), MISSIONS, DISHWASHERS_ONLY, named=False)

    assert len(chosen.kept) == 10
    assert len(chosen.skipped) == 20


def test_a_feed_with_every_category_keeps_every_mission() -> None:
    chosen = follow_feed(choose_missions("all", MISSIONS), MISSIONS, EVERY_CATEGORY, named=False)

    assert len(chosen.kept) == 30
    assert chosen.skipped == ()


def test_a_named_mission_of_a_missing_category_is_an_error() -> None:
    missions = choose_missions("slim-quiet-dishwasher,narrow-fridge-freezer", MISSIONS)

    with pytest.raises(PlanError) as raised:
        follow_feed(missions, MISSIONS, DISHWASHERS_ONLY, named=True)

    assert str(raised.value) == (
        "The feed has no refrigerator products, so it can't run narrow-fridge-freezer."
    )


def test_named_missions_of_two_missing_categories_are_named_together() -> None:
    missions = choose_missions("narrow-fridge-freezer,shallow-washer", MISSIONS)

    with pytest.raises(PlanError) as raised:
        follow_feed(missions, MISSIONS, DISHWASHERS_ONLY, named=True)

    assert str(raised.value) == (
        "The feed has no refrigerator or washing machine products, so it can't run "
        "narrow-fridge-freezer, shallow-washer."
    )


def test_a_plan_with_no_mission_left_is_an_error() -> None:
    with pytest.raises(PlanError, match="no mission"):
        follow_feed(choose_missions("core", MISSIONS), MISSIONS, frozenset(), named=False)


# Stage 6: reasoning effort and max steps as plan dimensions, for the sweep.


def test_a_grid_plan_has_4_agent_and_2_workflow_setups_per_persona_mission_and_repeat() -> None:
    cells = plan(
        personas=("careful/v1",),
        missions=("slim-quiet-dishwasher",),
        runners=("agent", "workflow"),
        efforts=("low", "high"),
        max_steps=(4, 8),
    ).cells()

    setups = [(cell.runner, cell.effort, cell.max_steps) for cell in cells]
    assert setups == [
        ("agent", "low", 4),
        ("agent", "low", 8),
        ("agent", "high", 4),
        ("agent", "high", 8),
        ("workflow", "low", 3),
        ("workflow", "high", 3),
    ]


def test_a_cell_carries_its_effort_and_max_steps_and_its_label_shows_them() -> None:
    cell = Cell("careful/v1", "slim-quiet-dishwasher", 1, "agent", "low", 4)

    assert (cell.effort, cell.max_steps) == ("low", 4)
    assert cell.label() == "careful/v1 slim-quiet-dishwasher #1 agent/low/4"


def test_a_cell_with_the_runners_defaults_keeps_its_stage_5_label() -> None:
    assert Cell(None, "shallow-washer", 2, "agent").label() == "none shallow-washer #2 agent"
    assert Cell(None, "shallow-washer", 1, "workflow").label() == "none shallow-washer #1 workflow"


def test_a_workflow_cell_always_has_its_fixed_3_steps() -> None:
    assert Cell(None, "shallow-washer", 1, "workflow", None, 8).max_steps == 3
    assert Cell(None, "shallow-washer", 1, "workflow") == Cell(
        None, "shallow-washer", 1, "workflow", None, 3
    )


def test_a_stage_5_plan_reads_as_no_effort_and_8_steps_with_unchanged_cells() -> None:
    stage_5 = {
        "personas": ["careful/v1"],
        "missions": ["slim-quiet-dishwasher"],
        "repeats": 2,
        "runners": ["agent", "workflow"],
        "prompt_id": "shopper/v2",
        "model": "groq:openai/gpt-oss-20b",
        "feed_fingerprint": "abc123",
    }

    read = Plan.from_mapping(stage_5)

    assert (read.efforts, read.max_steps) == ((None,), (8,))
    assert read.cells() == (
        Cell("careful/v1", "slim-quiet-dishwasher", 1, "agent"),
        Cell("careful/v1", "slim-quiet-dishwasher", 1, "workflow"),
        Cell("careful/v1", "slim-quiet-dishwasher", 2, "agent"),
        Cell("careful/v1", "slim-quiet-dishwasher", 2, "workflow"),
    )


def test_a_grid_plan_round_trips_with_default_written_for_no_effort() -> None:
    original = plan(efforts=(None, "low"), max_steps=(4,))

    mapping = original.to_mapping()

    assert mapping["efforts"] == ["default", "low"]
    assert mapping["max_steps"] == [4]
    assert Plan.from_mapping(mapping) == original


def test_a_sweep_plan_says_its_setups_can_be_eliminated_and_an_older_plan_says_not() -> None:
    sweep = plan(eliminates=True)

    assert Plan.from_mapping(sweep.to_mapping()).eliminates
    older = {key: value for key, value in plan().to_mapping().items() if key != "eliminates"}
    assert not Plan.from_mapping(older).eliminates

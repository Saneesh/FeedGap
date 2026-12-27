"""The eval set: which personas, missions and repeats every setup is measured on (task 1.2).

The feed is built in memory from the default seed, as `feedgap data generate --clean` would write
it, so these tests write no files and call no model.
"""

from decimal import Decimal

import pytest

from feedgap.evals.setups import EvalSetError, build_eval_set, clean_truth
from feedgap.packs.pack import load_packs
from feedgap.personas.loader import persona_ids
from feedgap.shop.filters import Filter
from feedgap.shop.missions import Mission, load_missions
from feedgap.synth.generate import generate_clean_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

PACKS = load_packs()
MISSIONS = load_missions(packs=PACKS)
CLEAN = generate_clean_catalog(seed=DEFAULT_SEED, count=DEFAULT_COUNT, packs=PACKS)
TRUTH = clean_truth(CLEAN.products, PACKS)


def test_default_eval_set_is_3_personas_by_6_core_missions_by_1_repeat() -> None:
    eval_set = build_eval_set(MISSIONS, TRUTH, persona_ids())

    assert eval_set.personas == ("careful/v1", "hurried/v1", "text_first/v1")
    assert len(eval_set.missions) == 6
    assert eval_set.repeats == 1
    assert eval_set.cell_count == 18


def test_a_mission_no_clean_product_meets_fails_naming_it() -> None:
    impossible = Mission(
        id="huge-dishwasher",
        category="dishwasher",
        request="A dishwasher at least 5 metres wide.",
        requirements=(Filter(field="width", operator="min", value=Decimal(500), unit="cm"),),
        core=True,
    )

    with pytest.raises(EvalSetError, match="huge-dishwasher"):
        build_eval_set({**MISSIONS, impossible.id: impossible}, TRUTH, persona_ids())


def test_every_core_mission_has_a_relevant_product_on_the_clean_feed() -> None:
    core = [mission for mission in MISSIONS.values() if mission.core]

    assert core
    for mission in core:
        assert TRUTH.relevant_ids(mission), mission.id


def test_options_choose_personas_missions_and_repeats() -> None:
    eval_set = build_eval_set(
        MISSIONS,
        TRUTH,
        persona_ids(),
        personas="careful/v1",
        missions_text="slim-quiet-dishwasher,shallow-washer",
        repeats=2,
    )

    assert eval_set.personas == ("careful/v1",)
    assert eval_set.missions == ("slim-quiet-dishwasher", "shallow-washer")
    assert eval_set.cell_count == 4


def test_an_unknown_persona_fails_naming_it() -> None:
    with pytest.raises(EvalSetError, match="nobody/v1"):
        build_eval_set(MISSIONS, TRUTH, persona_ids(), personas="nobody/v1")

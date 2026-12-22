"""Tests for the missions that ship with FeedGap.

Since stage 5 the missions are also the retrieval queries, so this file has 30 of them: 10 per
category, of which the original six (2 per category) are marked `core` for the swarm's default plan.
"""

import json
from collections import Counter

from feedgap.packs.pack import load_packs
from feedgap.shop.missions import load_missions, shipped_missions_path

# The six stage 2 missions. They stay the core set, so earlier results remain comparable.
CORE = {
    "slim-quiet-dishwasher",
    "family-dishwasher",
    "narrow-fridge-freezer",
    "compact-quiet-fridge",
    "big-drum-washer",
    "shallow-washer",
}


def test_shipped_missions_have_ten_per_category() -> None:
    missions = load_missions()

    assert len(missions) == 30
    per_category = Counter(mission.category for mission in missions.values())
    assert per_category == {category: 10 for category in load_packs()}


def test_the_six_original_missions_are_core_with_two_per_category() -> None:
    core = [mission for mission in load_missions().values() if mission.core]

    assert {mission.id for mission in core} == CORE
    assert Counter(mission.category for mission in core) == {
        category: 2 for category in load_packs()
    }


def test_shipped_mission_ids_are_unique() -> None:
    raw = json.loads(shipped_missions_path().read_text(encoding="utf-8"))["missions"]

    assert len(load_missions()) == len(raw)

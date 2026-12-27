"""Setups and the grid (task 4.1): the shopper settings a sweep compares, named by ID."""

from feedgap.evals.setups import DEFAULT_GRID, Grid, Setup


def test_an_agent_setup_is_named_runner_effort_steps() -> None:
    assert Setup.of("agent", "low", 4).id == "agent/low/4"


def test_a_workflow_with_no_effort_is_workflow_default_3_whatever_steps_it_is_given() -> None:
    assert Setup.of("workflow", None, 8).id == "workflow/default/3"
    assert Setup.of("workflow", None, 8).max_steps == 3


def test_the_default_grid_is_9_setups_6_agent_and_3_workflow() -> None:
    setups = DEFAULT_GRID.setups()

    ids = [setup.id for setup in setups]
    assert ids == [
        "agent/low/4",
        "agent/low/8",
        "agent/medium/4",
        "agent/medium/8",
        "agent/high/4",
        "agent/high/8",
        "workflow/low/3",
        "workflow/medium/3",
        "workflow/high/3",
    ]


def test_a_grid_lists_each_workflow_setup_once_whatever_the_max_steps() -> None:
    setups = Grid(runners=("workflow",), efforts=(None, "low"), max_steps=(4, 8)).setups()

    assert [setup.id for setup in setups] == ["workflow/default/3", "workflow/low/3"]


def test_the_baseline_is_agent_default_8() -> None:
    assert Setup.of("agent", None, 8).is_baseline
    assert not Setup.of("agent", "low", 8).is_baseline

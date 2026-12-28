"""Tests for the Fixer's and the Critic's prompts: what each must tell its model."""

from feedgap.prompts.loader import load_prompt


def test_fixer_v1_loads_with_its_id() -> None:
    assert load_prompt("fixer/v1").id == "fixer/v1"


def test_fixer_v1_says_to_answer_not_found_rather_than_guess() -> None:
    text = load_prompt("fixer/v1").text.lower()

    assert "not found" in text
    assert "never guess" in text


def test_fixer_v1_says_to_quote_exactly_and_names_its_tool_and_sources() -> None:
    text = load_prompt("fixer/v1").text.lower()

    assert "copied exactly" in text
    assert "submit_answer" in text
    for source in ("title", "bullets", "description"):
        assert source in text


def test_critic_v1_loads_with_its_id() -> None:
    assert load_prompt("critic/v1").id == "critic/v1"


def test_critic_v1_says_to_judge_only_the_quote_and_the_text() -> None:
    text = load_prompt("critic/v1").text.lower()

    assert "only the quote and the listing text" in text
    assert "submit_verdict" in text
    assert "reject" in text

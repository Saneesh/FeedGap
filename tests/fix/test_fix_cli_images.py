"""Tests for `feedgap fix --images` (stage 8), with fake models and no network.

The image pass reads the text pass's results and runs each job it ended `not_found`. Everything
that can be wrong is checked before the first call: the text results, and whether the `vision`
role's model reads images.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fix_fakes import NOT_FOUND, AcceptingCritic, ListingFixer, answer, verdict
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field
from typer.testing import CliRunner

from feedgap import cli
from feedgap.catalog.product import Attribute, Product
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.feed.jsonl import export_feed
from feedgap.fix import command as fix_command
from feedgap.fix.fixer import TRANSCRIPT_HEADING
from feedgap.fix.proposals import read_proposals
from feedgap.gateway.retry import RateLimited

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

TEXT_OUT = Path("data") / "fixes" / "proposals.jsonl"
IMAGE_OUT = Path("data") / "fixes" / "image_proposals.jsonl"
TRANSCRIPT = "Specifications\nWidth 56.5 cm\nNoise 44 dB"
IMAGE_CLAIM = {
    "found": True,
    "value": "56.5",
    "unit": "cm",
    "source": "image",
    "quote": "Width 56.5 cm",
}


class ImageFixer(ListingFixer):
    """The listing Fixer, which also proposes the width from the transcript when it has one."""

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        request = str(messages[1].content)
        if TRANSCRIPT_HEADING not in request:
            return super()._generate(messages, stop, run_manager, **kwargs)
        self.calls.append(request.splitlines()[0])
        if self.limited_at == len(self.calls):
            raise RateLimited(864, "429 Too Many Requests")
        reply = answer(IMAGE_CLAIM if "Field: width" in request else NOT_FOUND)
        return ChatResult(generations=[ChatGeneration(message=reply)])


class ImageReader(BaseChatModel):
    """The vision model: copies the image's text, or, asked as the image Critic, accepts."""

    calls: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "image-reader"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ImageReader":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        content = messages[1].content
        judging = isinstance(content, list) and any(
            isinstance(block, dict) and block.get("type") == "text" for block in content
        )
        self.calls.append("critic" if judging else "transcribe")
        reply = verdict(True, "The image states it.") if judging else AIMessage(TRANSCRIPT)
        return ChatResult(generations=[ChatGeneration(message=reply)])


class Fakes:
    def __init__(self) -> None:
        self.fixer = ImageFixer()
        self.vision = ImageReader()


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    made = Fakes()

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        if role is Role.FIXER:
            return made.fixer
        if role is Role.VISION:
            return made.vision
        return AcceptingCritic()

    monkeypatch.setattr(fix_command, "chat_model_for", fake_chat_model_for)
    return made


@pytest.fixture
def vision_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_MODEL_VISION", "groq:qwen/qwen3.8-27b")


def _dishwasher(product_id: str, description: str = "", **empty: Attribute) -> Product:
    attributes = {
        "width": Attribute(value=Decimal("60"), unit="cm"),
        "height": Attribute(value=Decimal("85"), unit="cm"),
        "depth": Attribute(value=Decimal("60"), unit="cm"),
        "place_settings": Attribute(value=Decimal("12"), unit="pcs"),
        "noise": Attribute(value=Decimal("44"), unit="dB"),
    }
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        description=description,
        images=(f"images/{product_id}.png",),
        attributes=attributes | empty,
    )


@pytest.fixture
def image_feed(tmp_path: Path) -> Path:
    """Three text jobs: one the text states, two it doesn't; every product has a spec image."""
    path = tmp_path / "shop" / "feed.jsonl"
    (path.parent / "images").mkdir(parents=True)
    products = (
        _dishwasher("DW-016", "It fits a W565×H870×D600mm space.", width=Attribute()),
        _dishwasher("DW-020", "A quiet dishwasher.", width=Attribute()),
        _dishwasher("DW-021", "A quiet dishwasher.", noise=Attribute()),
    )
    export_feed(products, path)
    for product in products:
        (path.parent / product.images[0]).write_bytes(b"\x89PNG fake")
    return path


def _text_pass(feed: Path) -> None:
    result = runner.invoke(cli.app, ["fix", str(feed)])
    assert result.exit_code == 0, result.output


@pytest.mark.usefixtures("vision_model")
def test_images_runs_the_text_passs_not_found_jobs_into_its_own_file(
    fakes: Fakes, image_feed: Path
) -> None:
    _text_pass(image_feed)
    text_lines = TEXT_OUT.read_text(encoding="utf-8")

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert result.exit_code == 0, result.output
    lines = read_proposals(IMAGE_OUT)
    assert [(line.product_id, line.field, line.outcome, line.pass_) for line in lines] == [
        ("DW-020", "width", "proposed", "image"),
        ("DW-021", "noise", "not_found", "image"),
    ]
    assert lines[0].source == "image"
    assert fakes.vision.calls == ["transcribe", "critic", "transcribe"]
    assert TEXT_OUT.read_text(encoding="utf-8") == text_lines
    assert "Image fix run: 2 jobs to run, 0 already done" in result.output
    assert "Vision:  groq:qwen/qwen3.8-27b, prompts transcriber/v1, image_critic/v1" in (
        result.output
    )
    assert "Fixer:   groq:test-model, prompt fixer/v2" in result.output
    assert "[1/2] DW-020 width: proposed 56.5 cm" in result.output
    assert "Outcomes: proposed 1, not_found 1, rejected 0, error 0" in result.output


@pytest.mark.usefixtures("vision_model")
def test_limit_and_resume_work_on_the_image_file(fakes: Fakes, image_feed: Path) -> None:
    _text_pass(image_feed)

    first = runner.invoke(cli.app, ["fix", str(image_feed), "--images", "--limit", "1"])
    second = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert "1 job to run, 1 already done" in second.output
    assert len(read_proposals(IMAGE_OUT)) == 2


@pytest.mark.usefixtures("vision_model")
def test_text_results_and_out_can_be_elsewhere(
    fakes: Fakes, image_feed: Path, tmp_path: Path
) -> None:
    text = tmp_path / "text.jsonl"
    out = tmp_path / "images.jsonl"
    assert runner.invoke(cli.app, ["fix", str(image_feed), "--out", str(text)]).exit_code == 0

    result = runner.invoke(
        cli.app,
        ["fix", str(image_feed), "--images", "--text-results", str(text), "--out", str(out)],
    )

    assert result.exit_code == 0, result.output
    assert len(read_proposals(out)) == 2
    assert not IMAGE_OUT.exists()


@pytest.mark.usefixtures("vision_model")
def test_missing_text_results_are_refused_before_any_call(fakes: Fakes, image_feed: Path) -> None:
    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert result.exit_code == 1
    assert f"Run `feedgap fix {image_feed}` first" in result.output
    assert str(TEXT_OUT) in result.output
    assert (fakes.fixer.calls, fakes.vision.calls) == ([], [])


@pytest.mark.usefixtures("vision_model")
def test_unreadable_text_results_are_refused_before_any_call(
    fakes: Fakes, image_feed: Path
) -> None:
    TEXT_OUT.parent.mkdir(parents=True)
    TEXT_OUT.write_text('{"format_version": 2, "outcome": "proposed"\n', encoding="utf-8")

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert result.exit_code == 1
    assert "line 1" in result.output
    assert fakes.vision.calls == []


def test_a_vision_role_that_reads_no_images_is_refused_before_any_call(
    fakes: Fakes, image_feed: Path
) -> None:
    _text_pass(image_feed)
    fakes.fixer.calls.clear()

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert result.exit_code == 1
    assert "FEEDGAP_MODEL_VISION" in result.output
    assert "groq:test-model" in result.output
    assert (fakes.fixer.calls, fakes.vision.calls) == ([], [])
    assert not IMAGE_OUT.exists()


@pytest.mark.usefixtures("vision_model")
def test_a_daily_limit_stops_the_run_and_says_how_to_finish(fakes: Fakes, image_feed: Path) -> None:
    _text_pass(image_feed)
    fakes.fixer.calls.clear()
    fakes.fixer.limited_at = 2

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images"])

    assert result.exit_code == 1
    assert f"feedgap fix {image_feed} --images --out {IMAGE_OUT}" in result.output
    assert len(read_proposals(IMAGE_OUT)) == 1


# The image pass's dry run (task 4.2): bounds per model, since Groq limits each model separately.

REPO = Path(__file__).resolve().parents[2]
STAGE_7_FEED = REPO / "data" / "generated" / "feed.jsonl"
STAGE_7_RESULTS = REPO / "data" / "fixes" / "proposals.jsonl"


@pytest.mark.usefixtures("vision_model")
def test_dry_run_lists_the_jobs_and_bounds_each_model(fakes: Fakes, image_feed: Path) -> None:
    _text_pass(image_feed)
    fakes.fixer.calls.clear()

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images", "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "Dry run: 2 image jobs, at most 10 calls" in result.output
    assert "  DW-020 width (missing)" in result.output
    assert "  DW-021 noise (missing)" in result.output
    assert (
        "Requests: groq:qwen/qwen3.8-27b at most 6 (2 transcriptions, 4 image Critic calls), "
        "1 day at 100 requests a day"
    ) in result.output
    assert "          groq:test-model at most 4 (Fixer calls), 1 day at 100 requests a day" in (
        result.output
    )
    assert "moving up to 2 of a job's requests off the vision model" in result.output
    assert "Vision tokens: at most " in result.output
    # groq:test-model has no price, so no cost bound can be given.
    assert "Cost:     not known: groq:test-model has no price" in result.output
    assert "No model was called and nothing was written." in result.output
    assert (fakes.fixer.calls, fakes.vision.calls) == ([], [])
    assert not IMAGE_OUT.exists()


@pytest.mark.usefixtures("vision_model")
def test_the_dry_runs_cost_bound_counts_images_at_their_image_tokens(
    monkeypatch: pytest.MonkeyPatch, fakes: Fakes, image_feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    _text_pass(image_feed)

    result = runner.invoke(cli.app, ["fix", str(image_feed), "--images", "--dry-run"])

    assert result.exit_code == 0, result.output
    cost = next(line for line in result.output.splitlines() if line.startswith("Cost:"))
    bound = Decimal(cost.split("$")[1].split()[0])
    # Per job, 3 vision calls of about 2,100 input tokens and 1,024 output at $0.80 and $4.00 a
    # million is about $0.018; by characters the 9-byte fake image would count almost nothing, so
    # a bound near $0.04 for 2 jobs shows each image is counted at 2,048 tokens.
    assert Decimal("0.03") < bound < Decimal("0.06")


@pytest.mark.usefixtures("vision_model")
def test_dry_run_on_stage_7s_results_is_24_jobs_72_vision_and_48_fixer_requests(
    monkeypatch: pytest.MonkeyPatch, fakes: Fakes
) -> None:
    if not (STAGE_7_FEED.exists() and STAGE_7_RESULTS.exists()):
        pytest.skip("the generated feed or stage 7's live results are not in this checkout")
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")

    result = runner.invoke(
        cli.app,
        [
            "fix",
            str(STAGE_7_FEED),
            "--images",
            "--dry-run",
            "--text-results",
            str(STAGE_7_RESULTS),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Dry run: 24 image jobs, at most 120 calls" in result.output
    assert "groq:qwen/qwen3.8-27b at most 72 (24 transcriptions, 48 image Critic calls)" in (
        result.output
    )
    assert "groq:openai/gpt-oss-20b at most 48 (Fixer calls)" in result.output
    assert (fakes.fixer.calls, fakes.vision.calls) == ([], [])

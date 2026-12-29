"""Tests for format version 2 of the proposals file (stage 8).

Version 2 adds `pass` (`text` or `image`), and an image line adds the image's path, its transcript
and, when the job ended with no Fixer answer, the reason. A version 1 line, as stage 7 wrote it,
still reads, as a text line. The image pass writes its own file, so each file resumes on its own.
"""

import json
from pathlib import Path

import pytest
from fix_fakes import GOOD, JOB, PRODUCT, ScriptedModel, answer, roles, verdict
from langchain_core.messages import AIMessage

from feedgap.config.model_ref import ModelRef
from feedgap.fix.critic import IMAGE_CRITIC_PROMPT_ID
from feedgap.fix.fixer import FIXER_IMAGE_PROMPT_ID
from feedgap.fix.loop import ImagePass, JobResult, RoleModel, run_fix_job
from feedgap.fix.proposals import (
    DEFAULT_IMAGE_PROPOSALS,
    FORMAT_VERSION,
    ProposalsError,
    append_result,
    done_jobs,
    read_proposals,
)
from feedgap.fix.vision import TRANSCRIBER_PROMPT_ID
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PACK = load_packs()["dishwasher"]
VISION_REF = ModelRef(provider="groq", model_id="qwen/qwen3.8-27b")
TRANSCRIPT = "Specifications\nWidth 56.5 cm"
IMAGE_CLAIM = {
    "found": True,
    "value": "56.5",
    "unit": "cm",
    "source": "image",
    "quote": "Width 56.5 cm",
}
# From the repository root, since the tests run in a temporary folder (see conftest.py).
STAGE_7_FILE = Path(__file__).resolve().parents[2] / "data" / "fixes" / "proposals.jsonl"


def _text_job() -> JobResult:
    fixer, critic, _, _ = roles([answer(GOOD)], [verdict(True)])
    return run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic)


def _image_job(tmp_path: Path, *, with_image: bool = True) -> JobResult:
    (tmp_path / "images").mkdir(exist_ok=True)
    (tmp_path / "images" / "DW-016.png").write_bytes(b"\x89PNG fake")
    vision = ScriptedModel(replies=[AIMessage(TRANSCRIPT), verdict(True)])
    fixer, critic, _, _ = roles([answer(IMAGE_CLAIM)], [])
    image = ImagePass(
        feed=tmp_path / "feed.jsonl",
        transcriber=RoleModel(
            model=vision, ref=VISION_REF, prompt=load_prompt(TRANSCRIBER_PROMPT_ID)
        ),
        critic=RoleModel(model=vision, ref=VISION_REF, prompt=load_prompt(IMAGE_CRITIC_PROMPT_ID)),
    )
    product = PRODUCT.model_copy(update={"images": ("images/DW-016.png",) if with_image else ()})
    image_fixer = RoleModel(
        model=fixer.model, ref=fixer.ref, prompt=load_prompt(FIXER_IMAGE_PROMPT_ID)
    )
    return run_fix_job(JOB, product, PACK, fixer=image_fixer, critic=critic, image=image)


def _written(path: Path) -> dict[str, object]:
    (line,) = path.read_text(encoding="utf-8").splitlines()
    return json.loads(line)


def test_a_new_text_line_is_version_2_with_pass_text(tmp_path: Path) -> None:
    path = tmp_path / "proposals.jsonl"

    append_result(path, _text_job())

    data = _written(path)
    assert FORMAT_VERSION == 2
    assert data["format_version"] == 2
    assert data["pass"] == "text"
    assert (data["image"], data["transcript"], data["reason"]) == (None, None, None)


def test_an_image_line_holds_the_image_path_and_the_transcript(tmp_path: Path) -> None:
    path = tmp_path / "image_proposals.jsonl"

    append_result(path, _image_job(tmp_path))

    data = _written(path)
    assert data["pass"] == "image"
    assert data["image"] == "images/DW-016.png"
    assert data["transcript"] == TRANSCRIPT
    assert data["source"] == "image"
    rounds = data["rounds"]
    assert isinstance(rounds, list)
    calls = rounds[0]["calls"]
    assert [call["role"] for call in calls] == ["vision", "fixer", "critic"]
    assert calls[0]["prompt_id"] == "transcriber/v1"
    # The image's data is never in the file, only its path.
    assert "base64" not in path.read_text(encoding="utf-8")


def test_an_image_job_with_no_image_records_why(tmp_path: Path) -> None:
    path = tmp_path / "image_proposals.jsonl"

    append_result(path, _image_job(tmp_path, with_image=False))

    data = _written(path)
    assert (data["pass"], data["outcome"]) == ("image", "not_found")
    assert data["reason"] == "Product DW-016 has no image."
    assert data["rounds"] == []


def test_the_lines_read_back_with_their_pass(tmp_path: Path) -> None:
    path = tmp_path / "image_proposals.jsonl"
    append_result(path, _image_job(tmp_path))

    (line,) = read_proposals(path)

    assert line.pass_ == "image"
    assert line.image == "images/DW-016.png"
    assert line.transcript == TRANSCRIPT


def test_a_version_1_line_reads_as_a_text_line(tmp_path: Path) -> None:
    path = tmp_path / "old.jsonl"
    append_result(path, _text_job())
    data = _written(path)
    for key in ("pass", "image", "transcript", "reason"):
        del data[key]
    path.write_text(json.dumps(data | {"format_version": 1}) + "\n", encoding="utf-8")

    (line,) = read_proposals(path)

    assert line.format_version == 1
    assert line.pass_ == "text"


def test_a_version_1_line_cannot_claim_the_image_pass(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    append_result(path, _text_job())
    data = _written(path) | {"format_version": 1, "pass": "image"}
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")

    with pytest.raises(ProposalsError, match="line 1"):
        read_proposals(path)


def test_stage_7s_file_still_reads_as_text_lines() -> None:
    if not STAGE_7_FILE.exists():
        pytest.skip("stage 7's live results are not in this checkout")

    lines = read_proposals(STAGE_7_FILE)

    assert len(lines) == 32
    assert {line.format_version for line in lines} == {1}
    assert {line.pass_ for line in lines} == {"text"}


def test_each_file_resumes_on_its_own(tmp_path: Path) -> None:
    text_file = tmp_path / "proposals.jsonl"
    image_file = tmp_path / "image_proposals.jsonl"
    append_result(text_file, _text_job())

    assert done_jobs(read_proposals(text_file)) == {("demo", "DW-016", "width")}
    assert done_jobs(read_proposals(image_file)) == set()
    assert Path("data/fixes/image_proposals.jsonl") == DEFAULT_IMAGE_PROPOSALS

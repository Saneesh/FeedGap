"""Tests for the image Critic (stage 8): a fresh reading of the spec image itself.

The transcript is what a misread would corrupt, so the image Critic never sees it, beyond the
claim's own quote. It reads the image afresh, which makes it an independent check of the one step
code can't check (design.md, decision 3).
"""

import base64
from decimal import Decimal
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.messages.block_translators.openai import convert_to_openai_data_block
from langchain_core.outputs import ChatResult
from pydantic import Field

from feedgap.catalog.product import Product
from feedgap.config.roles import Role
from feedgap.fix.claim import Claim
from feedgap.fix.critic import (
    IMAGE_CRITIC_FORCES_TOOL,
    IMAGE_CRITIC_MODEL_ROLE,
    IMAGE_CRITIC_PROMPT_ID,
    IMAGE_CRITIC_RECORD_ROLE,
    SUBMIT_VERDICT,
    bind_tool,
    image_critic_messages,
    parse_verdict,
)
from feedgap.fix.loop import submit_verdict_tool
from feedgap.fix.vision import SpecImage
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PNG = b"\x89PNG fake spec image"
WIDTH = load_packs()["dishwasher"].field("width")
PRODUCT = Product(
    product_id="DW-010",
    category="dishwasher",
    title="Brightwell Prime Dishwasher",
    bullets=("Quiet: 42 dB",),
    description="A quiet dishwasher.",
)
CLAIM = Claim(value=Decimal("55.5"), unit="cm", source="image", quote="Width 55.5 cm")
# A transcript line the claim doesn't quote: it must not reach the Critic.
OTHER_LINE = "Depth 63.5 cm"


def _image(tmp_path: Path) -> SpecImage:
    path = tmp_path / "images" / "DW-010.png"
    path.parent.mkdir()
    path.write_bytes(PNG)
    return SpecImage(path=path, name="images/DW-010.png")


def test_the_image_critic_sees_the_prompt_then_the_field_the_claim_and_the_image(
    tmp_path: Path,
) -> None:
    prompt = load_prompt(IMAGE_CRITIC_PROMPT_ID)

    system, request = image_critic_messages(prompt, WIDTH, CLAIM, PRODUCT, _image(tmp_path))

    assert isinstance(system, SystemMessage)
    assert system.content == prompt.text
    assert isinstance(request, HumanMessage)
    assert isinstance(request.content, list)
    text, image = request.content
    assert text == {
        "type": "text",
        "text": (
            "Product DW-010, a dishwasher.\n"
            "Field: width, a length, in cm.\n"
            "Claimed value: 55.5 cm, from the spec image.\n"
            'Quote: "Width 55.5 cm"'
        ),
    }
    assert isinstance(image, dict)
    encoded = base64.b64encode(PNG).decode("ascii")
    assert convert_to_openai_data_block(image)["image_url"]["url"] == (
        f"data:image/png;base64,{encoded}"
    )


def test_no_transcript_or_listing_text_reaches_the_image_critic(tmp_path: Path) -> None:
    prompt = load_prompt(IMAGE_CRITIC_PROMPT_ID)

    messages = image_critic_messages(prompt, WIDTH, CLAIM, PRODUCT, _image(tmp_path))

    text = " ".join(str(message.content) for message in messages)
    assert OTHER_LINE not in text
    assert "transcript" not in str(messages[1].content).lower()
    assert PRODUCT.description not in text
    assert "Quiet: 42 dB" not in text


def test_the_prompt_is_image_critic_v1_on_the_vision_model_recorded_as_critic() -> None:
    assert IMAGE_CRITIC_PROMPT_ID == "image_critic/v1"
    assert IMAGE_CRITIC_MODEL_ROLE is Role.VISION
    assert IMAGE_CRITIC_RECORD_ROLE == "critic"


class _BindingRecorder(BaseChatModel):
    """Records how `bind_tools` was called; never generates."""

    calls: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "binding-recorder"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_BindingRecorder":
        self.calls.append({"tools": [tool.name for tool in tools], **kwargs})
        return self

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise AssertionError("no call is made")


def test_the_verdict_tool_is_forced_or_auto_by_one_setting() -> None:
    assert IMAGE_CRITIC_FORCES_TOOL is True  # Until the live probe (task 5.1) says otherwise.
    tool = submit_verdict_tool()
    forced, auto = _BindingRecorder(), _BindingRecorder()

    bind_tool(forced, tool, forced=True)
    bind_tool(auto, tool, forced=False)

    assert forced.calls == [{"tools": [SUBMIT_VERDICT], "tool_choice": SUBMIT_VERDICT}]
    assert auto.calls == [{"tools": [SUBMIT_VERDICT], "tool_choice": "auto"}]


def test_with_auto_a_reply_with_no_tool_call_is_a_reject_saying_why() -> None:
    verdict = parse_verdict(AIMessage("The image shows a width of 55.5 cm, so I accept."))

    assert not verdict.accept
    assert verdict.reason == "The Critic's verdict couldn't be read: no submit_verdict call."

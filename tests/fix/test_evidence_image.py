"""Tests for the evidence check on a claim quoting the spec image's transcript (stage 8).

The transcript is to an image job what the description is to a text job: the text the quote must
be found in. A quote from `image` must sit within one transcript line, as a bullets quote sits in
one bullet point, so joining two table rows can't make a quote. Every other rule applies unchanged.
"""

from decimal import Decimal

from fix_fakes import PRODUCT

from feedgap.fix.claim import Claim
from feedgap.fix.evidence import check_claim
from feedgap.fix.vision import Transcript
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]
TRANSCRIPT = Transcript(
    text="Brightwell Studio Dishwasher\nSpecifications\nWidth 55.5 cm\nHeight 83.5 cm\n"
    "Depth 63.5 cm\nPlace settings 12\nNoise 42 dB"
)


def _claim(quote: str, value: str = "55.5", source: str = "image") -> Claim:
    return Claim(value=Decimal(value), unit="cm", source=source, quote=quote)


def test_a_quote_from_the_transcript_passes_ignoring_case_and_spaces() -> None:
    result = check_claim(_claim("width  55.5 CM"), PRODUCT, PACK, "width", TRANSCRIPT)

    assert result.passed, result.reasons


def test_a_quote_across_two_lines_fails() -> None:
    result = check_claim(_claim("55.5 cm Height"), PRODUCT, PACK, "width", TRANSCRIPT)

    assert result.reasons[0] == (
        "The quote '55.5 cm Height' isn't in any one line of the image's transcript."
    )


def test_a_quote_the_transcript_does_not_hold_fails() -> None:
    result = check_claim(_claim("Width 55.5 cm wide"), PRODUCT, PACK, "width", TRANSCRIPT)

    assert not result.passed
    assert "isn't in any one line of the image's transcript" in result.reasons[0]


def test_the_depths_line_quoted_for_the_width_fails_naming_the_depth() -> None:
    result = check_claim(_claim("Depth 63.5 cm", "63.5"), PRODUCT, PACK, "width", TRANSCRIPT)

    assert result.reasons == ("The quote gives 63.5 cm as the depth, not the width.",)


def test_the_other_rules_apply_to_an_image_quote() -> None:
    wrong_number = check_claim(_claim("Width 55.5 cm", "56"), PRODUCT, PACK, "width", TRANSCRIPT)

    assert wrong_number.reasons == ("The quote doesn't state 56.",)


def test_in_an_image_job_the_text_sources_still_work() -> None:
    claim = _claim("W565×H870×D600mm", "565", "description")
    claim = Claim(value=claim.value, unit="mm", source=claim.source, quote=claim.quote)

    assert check_claim(claim, PRODUCT, PACK, "width", TRANSCRIPT).passed


def test_in_an_image_job_an_unknown_source_names_image_among_the_sources() -> None:
    result = check_claim(
        _claim("Width 55.5 cm", source="photo"), PRODUCT, PACK, "width", TRANSCRIPT
    )

    assert result.reasons[0] == "'photo' isn't a source; use title, bullets, description or image."


def test_without_a_transcript_image_is_still_an_unknown_source() -> None:
    result = check_claim(_claim("Width 55.5 cm"), PRODUCT, PACK, "width")

    assert result.reasons[0] == "'image' isn't a source; use title, bullets or description."

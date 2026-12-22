from langchain_core.tools import BaseTool, StructuredTool

from feedgap.telemetry.fingerprints import prompt_fingerprint, tools_fingerprint


def _search(query: str) -> str:
    return query


def _read(product_id: str) -> str:
    return product_id


def _tools(search_description: str = "Search the catalog.") -> list[BaseTool]:
    return [
        StructuredTool.from_function(_search, name="search", description=search_description),
        StructuredTool.from_function(_read, name="read", description="Read one product."),
    ]


def test_prompt_texts_one_word_apart_have_different_fingerprints() -> None:
    first = prompt_fingerprint("You are a careful shopper.")
    second = prompt_fingerprint("You are a patient shopper.")

    assert first != second


def test_identical_prompt_texts_have_equal_fingerprints() -> None:
    assert prompt_fingerprint("Same text.") == prompt_fingerprint("Same text.")


def test_fingerprint_is_a_sha256_hex_digest() -> None:
    fingerprint = prompt_fingerprint("Any text.")

    assert len(fingerprint) == 64
    assert set(fingerprint) <= set("0123456789abcdef")


def test_same_tools_have_equal_fingerprints() -> None:
    assert tools_fingerprint(_tools()) == tools_fingerprint(_tools())


def test_changing_one_tool_description_changes_the_fingerprint() -> None:
    changed = _tools(search_description="Search titles and descriptions too.")

    assert tools_fingerprint(changed) != tools_fingerprint(_tools())

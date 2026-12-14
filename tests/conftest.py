import os
from pathlib import Path

import pytest

PROVIDER_KEYS = ("GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY")


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Hide the developer's real settings: no FeedGap variables, no keys, an empty folder."""
    for name in list(os.environ):
        if name.upper().startswith("FEEDGAP_") or name.upper() in PROVIDER_KEYS:
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    return tmp_path

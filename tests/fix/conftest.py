"""Fixtures for the fix command tests: no network, an empty folder, settings and a small feed."""

import socket
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.feed.jsonl import export_feed


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a network connection."""

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("feedgap fix tests must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


@pytest.fixture
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run in an empty folder with tracing off and rate limits far above what a test uses."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FEEDGAP_TRACING", "off")
    monkeypatch.setenv("FEEDGAP_RATE_RPM", "100000")
    monkeypatch.setenv("FEEDGAP_RATE_TPM", "100000000")


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:test-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")


def dishwasher(product_id: str, description: str = "", **empty: Attribute) -> Product:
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
        attributes=attributes | empty,
    )


@pytest.fixture
def fix_feed(tmp_path: Path) -> Path:
    """Three fix jobs: one width the text states, and two fields it doesn't."""
    path = tmp_path / "feed.jsonl"
    export_feed(
        (
            dishwasher("DW-001"),
            dishwasher("DW-016", "It fits a W565×H870×D600mm space.", width=Attribute()),
            dishwasher("DW-020", "A quiet dishwasher.", width=Attribute()),
            dishwasher("DW-021", "A quiet dishwasher.", noise=Attribute()),
        ),
        path,
    )
    return path

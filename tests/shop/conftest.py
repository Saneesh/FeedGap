"""Fixtures for the shopper tests: a small hand-written feed, and a setup for command tests.

pytest loads `conftest.py` automatically: its fixtures are available to every test in this folder.
"""

import socket
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.feed.jsonl import export_feed
from feedgap.packs.pack import load_packs
from feedgap.shop.view import FeedView


def _dishwasher(product_id: str, width: Attribute, **extra: object) -> Product:
    return Product.model_validate(
        {
            "product_id": product_id,
            "category": "dishwasher",
            "title": f"Dishwasher {product_id}",
            "attributes": {"width": width, "noise": Attribute(value=Decimal(44), unit="dB")},
        }
        | extra
    )


def _cm(value: str) -> Attribute:
    return Attribute(value=Decimal(value), unit="cm")


@pytest.fixture
def view() -> FeedView:
    products = (
        _dishwasher("DW-005", _cm("60")),
        _dishwasher("DW-001", _cm("44.5")),
        _dishwasher("DW-003", _cm("45")),
        _dishwasher("DW-002", _cm("45.5")),
        # Width only in the description: the attribute is empty.
        _dishwasher("DW-004", Attribute(), description="Compact: W450×D600mm, 9 place settings."),
        # Implausible: 4.5 cm is outside the pack's 40-65 cm range.
        _dishwasher("DW-006", _cm("4.5")),
        # Unusable unit: a width in kilograms.
        _dishwasher("DW-007", Attribute(value=Decimal(44), unit="kg")),
        _dishwasher(
            "DW-008",
            _cm("42"),
            bullets=("Quiet: 44 dB", "Fits a 45 cm gap"),
            description="A slimline dishwasher.",
            images=("images/DW-008-spec.png",),
        ),
        Product(product_id="RF-001", category="refrigerator", title="Fridge freezer"),
    )
    return FeedView.of(products, load_packs())


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a network connection."""

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("feedgap shop tests must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


@pytest.fixture
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run in an empty folder with tracing off.

    The default run store and log file then land in the test's own folder, never in the
    repository's `data/runs/`, and no `.env` file is read. The response cache lands there too.

    The rate limits are set far above what a test uses: scripted replies often report no tokens,
    so each call's estimate stays in the window, and the free-tier limit would make the command
    really wait. The limiter's own tests use a fake clock instead.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FEEDGAP_TRACING", "off")
    monkeypatch.setenv("FEEDGAP_RATE_RPM", "100000")
    monkeypatch.setenv("FEEDGAP_RATE_TPM", "100000000")


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:test-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")


@pytest.fixture
def feed(tmp_path: Path) -> Path:
    def dishwasher(product_id: str, width: str) -> Product:
        return Product(
            product_id=product_id,
            category="dishwasher",
            title=f"Dishwasher {product_id}",
            attributes={
                "width": Attribute(value=Decimal(width), unit="cm"),
                "noise": Attribute(value=Decimal(44), unit="dB"),
            },
        )

    path = tmp_path / "feed.jsonl"
    export_feed((dishwasher("DW-001", "44.5"), dishwasher("DW-002", "60")), path)
    return path


@pytest.fixture
def full_feed(tmp_path: Path) -> Path:
    """A feed with one product in each shipped category, so every mission has products."""
    path = tmp_path / "full_feed.jsonl"
    export_feed(
        (
            Product(product_id="DW-001", category="dishwasher", title="Dishwasher"),
            Product(product_id="RF-001", category="refrigerator", title="Fridge"),
            Product(product_id="WM-001", category="washing_machine", title="Washer"),
        ),
        path,
    )
    return path

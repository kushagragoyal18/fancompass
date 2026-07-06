"""Shared fixtures. All tests run fully offline — no Anthropic key required."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services.stadium_service import StadiumService

FIXED_NOW = datetime(2026, 7, 7, 18, 0, tzinfo=timezone.utc)


@pytest.fixture()
def service() -> StadiumService:
    """Service with a frozen clock so congestion values are reproducible."""
    return StadiumService(clock=lambda: FIXED_NOW)


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    """Ensure tests never construct a real Anthropic client."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

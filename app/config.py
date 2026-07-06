"""Application configuration loaded from environment variables.

Secrets (the Anthropic API key) are never hardcoded or committed; they are
read from the environment at startup. See .env.example for the full list.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

DEFAULT_MODEL = "claude-opus-4-8"

# Rate limiting (per client IP, sliding window)
CHAT_RATE_LIMIT = 20          # requests
CHAT_RATE_WINDOW_SECONDS = 60

# Input bounds enforced by the API layer
MAX_MESSAGE_CHARS = 2000
MAX_HISTORY_TURNS = 20


@dataclass(frozen=True)
class Settings:
    """Runtime settings resolved once at import time."""

    anthropic_api_key: str | None = field(
        default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY") or None
    )
    model: str = field(
        default_factory=lambda: os.environ.get("FANCOMPASS_MODEL", DEFAULT_MODEL)
    )
    # Cloud hosts (Render, Railway, etc.) inject PORT and need a public bind;
    # locally we default to loopback on 8000.
    host: str = field(
        default_factory=lambda: os.environ.get(
            "FANCOMPASS_HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
        )
    )
    port: int = field(
        default_factory=lambda: int(
            os.environ.get("PORT", os.environ.get("FANCOMPASS_PORT", "8000"))
        )
    )

    @property
    def ai_enabled(self) -> bool:
        return self.anthropic_api_key is not None


def get_settings() -> Settings:
    """Build settings from the current environment (cheap; no caching so tests
    can manipulate the environment freely)."""
    return Settings()

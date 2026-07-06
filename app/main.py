"""FanCompass HTTP API and static frontend host.

Security posture:
- Strict input validation via Pydantic (bounded message/history sizes).
- Per-IP sliding-window rate limit on the chat endpoint.
- Security headers (CSP, no-sniff, frame deny) on every response.
- The Anthropic key never leaves the server; the browser only talks to this API.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.ai.assistant import StadiumAssistant
from app.config import (
    CHAT_RATE_LIMIT,
    CHAT_RATE_WINDOW_SECONDS,
    MAX_HISTORY_TURNS,
    MAX_MESSAGE_CHARS,
    STATIC_DIR,
    get_settings,
)
from app.services.stadium_service import (
    StadiumService,
    UnknownStadiumError,
    UnknownZoneError,
)


class RateLimiter:
    """Thread-safe in-memory sliding-window limiter keyed by client IP.

    Suitable for a single-process deployment; swap for Redis when scaling out.
    """

    def __init__(self, limit: int, window_seconds: float):
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    stadium_id: str = Field(default="nynj", pattern=r"^[a-z0-9\-]{1,32}$")
    history: list[HistoryTurn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)


class ChatResponse(BaseModel):
    reply: str
    source: Literal["claude", "fallback"]


def create_app(
    service: StadiumService | None = None,
    assistant: StadiumAssistant | None = None,
) -> FastAPI:
    """App factory — dependencies are injectable for tests."""
    settings = get_settings()
    service = service or StadiumService()
    assistant = assistant or StadiumAssistant(service, settings)
    limiter = RateLimiter(CHAT_RATE_LIMIT, CHAT_RATE_WINDOW_SECONDS)

    app = FastAPI(
        title="FanCompass",
        version=__version__,
        description="GenAI stadium assistant for the FIFA World Cup 2026.",
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(UnknownStadiumError)
    async def unknown_stadium(_: Request, exc: UnknownStadiumError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(UnknownZoneError)
    async def unknown_zone(_: Request, exc: UnknownZoneError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    # ------------------------------------------------------------------ API

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "ai_enabled": assistant.ai_enabled}

    @app.get("/api/stadiums")
    def stadiums() -> list[dict]:
        return service.list_stadiums()

    @app.get("/api/stadiums/{stadium_id}/gates")
    def gates(stadium_id: str) -> dict:
        return service.get_gate_status(stadium_id)

    @app.get("/api/stadiums/{stadium_id}/facilities")
    def facilities(
        stadium_id: str,
        facility_type: str | None = None,
        zone: str | None = None,
        accessible_only: bool = False,
    ) -> list[dict]:
        return service.find_facilities(
            stadium_id, facility_type=facility_type, zone=zone, accessible_only=accessible_only
        )

    @app.get("/api/stadiums/{stadium_id}/transport")
    def transport(stadium_id: str) -> list[dict]:
        return service.get_transport_status(stadium_id)

    @app.get("/api/stadiums/{stadium_id}/matches")
    def stadium_matches(stadium_id: str) -> list[dict]:
        return service.get_matches(stadium_id)

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(payload: ChatRequest, request: Request) -> ChatResponse:
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(client_ip):
            raise HTTPException(
                status_code=429,
                detail="Too many requests — please wait a moment before asking again.",
            )
        result = assistant.chat(
            payload.message,
            history=[turn.model_dump() for turn in payload.history],
            stadium_id=payload.stadium_id,
        )
        return ChatResponse(**result)

    # ------------------------------------------------------------- frontend

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    return app


app = create_app()

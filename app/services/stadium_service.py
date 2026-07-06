"""Domain logic for stadium operations.

This module is deliberately independent of the AI layer: every function here
is deterministic given a clock, which makes the "real-time" signals (gate
congestion, transport status) reproducible in tests while still changing over
time in a live demo.

In production these functions would be backed by turnstile telemetry, transit
APIs, and IoT crowd sensors; here they simulate those feeds with a stable
hash of (entity id, 10-minute time bucket).
"""

from __future__ import annotations

import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from zlib import crc32

from app.config import DATA_DIR

Clock = Callable[[], datetime]

# Congestion bands: (label, min wait minutes, max wait minutes)
_CONGESTION_BANDS = [
    ("low", 2, 5),
    ("moderate", 6, 12),
    ("high", 13, 25),
    ("very_high", 26, 40),
]

_WALK_MINUTES_PER_ZONE_HOP = 4

FACILITY_TYPES = {
    "restroom",
    "first_aid",
    "concession",
    "water_refill",
    "accessibility_services",
    "prayer_room",
    "lost_and_found",
}


class UnknownStadiumError(KeyError):
    """Raised when a stadium id does not exist in the dataset."""


class UnknownZoneError(ValueError):
    """Raised when a zone name does not exist for a stadium."""


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _score(entity_id: str, now: datetime) -> int:
    """Deterministic pseudo-load score in [0, 100) that shifts every 10 minutes."""
    bucket = int(now.timestamp() // 600)
    return crc32(f"{entity_id}:{bucket}".encode()) % 100


def _congestion_from_score(score: int) -> tuple[str, int]:
    """Map a load score to a (level, estimated wait minutes) pair."""
    if score < 40:
        band = _CONGESTION_BANDS[0]
    elif score < 70:
        band = _CONGESTION_BANDS[1]
    elif score < 90:
        band = _CONGESTION_BANDS[2]
    else:
        band = _CONGESTION_BANDS[3]
    label, lo, hi = band
    wait = lo + score % (hi - lo + 1)
    return label, wait


class StadiumService:
    """Read-only access + derived signals over the stadium dataset."""

    def __init__(self, data_path: Path | None = None, clock: Clock | None = None):
        path = data_path or (DATA_DIR / "stadiums.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self._stadiums: dict[str, dict[str, Any]] = {s["id"]: s for s in data["stadiums"]}
        self._matches: list[dict[str, Any]] = data["matches"]
        self._clock = clock or _default_clock

    # ------------------------------------------------------------------ core

    def list_stadiums(self) -> list[dict[str, Any]]:
        return [
            {"id": s["id"], "name": s["name"], "city": s["city"], "capacity": s["capacity"]}
            for s in self._stadiums.values()
        ]

    def get_stadium(self, stadium_id: str) -> dict[str, Any]:
        try:
            return self._stadiums[stadium_id]
        except KeyError:
            raise UnknownStadiumError(
                f"Unknown stadium '{stadium_id}'. Valid ids: {sorted(self._stadiums)}"
            ) from None

    # ------------------------------------------------------------- gates

    def get_gate_status(self, stadium_id: str, now: datetime | None = None) -> dict[str, Any]:
        """Current congestion per gate plus a recommendation.

        The recommended gate is the shortest wait; step-free gates win ties so
        the default suggestion is always accessible.
        """
        stadium = self.get_stadium(stadium_id)
        at = now or self._clock()
        gates = []
        for gate in stadium["gates"]:
            level, wait = _congestion_from_score(_score(gate["id"], at))
            gates.append(
                {
                    "id": gate["id"],
                    "name": gate["name"],
                    "zone": gate["zone"],
                    "serves_sections": gate["serves_sections"],
                    "step_free": gate["step_free"],
                    "congestion": level,
                    "estimated_wait_minutes": wait,
                }
            )
        recommended = min(gates, key=lambda g: (g["estimated_wait_minutes"], not g["step_free"]))
        return {"stadium": stadium["name"], "gates": gates, "recommended_gate": recommended}

    # -------------------------------------------------------- facilities

    def find_facilities(
        self,
        stadium_id: str,
        facility_type: str | None = None,
        zone: str | None = None,
        accessible_only: bool = False,
    ) -> list[dict[str, Any]]:
        stadium = self.get_stadium(stadium_id)
        results = stadium["facilities"]
        if facility_type:
            results = [f for f in results if f["type"] == facility_type]
        if zone:
            self._validate_zone(stadium, zone)
            results = [f for f in results if f["zone"] == zone]
        if accessible_only:
            results = [f for f in results if f["accessible"]]
        return results

    # ------------------------------------------------------------ routing

    def get_route(self, stadium_id: str, from_zone: str, to_zone: str) -> dict[str, Any]:
        """Shortest concourse route between two zones (BFS on zone adjacency)."""
        stadium = self.get_stadium(stadium_id)
        self._validate_zone(stadium, from_zone)
        self._validate_zone(stadium, to_zone)

        adjacency = stadium["zone_adjacency"]
        path = self._bfs(adjacency, from_zone, to_zone)
        steps = [f"Start at the {from_zone} concourse."]
        for hop in path[1:]:
            steps.append(f"Follow the concourse signage toward the {hop} zone.")
        steps.append(f"You have arrived at the {to_zone} zone.")
        return {
            "from_zone": from_zone,
            "to_zone": to_zone,
            "path": path,
            "steps": steps,
            "estimated_walk_minutes": (len(path) - 1) * _WALK_MINUTES_PER_ZONE_HOP,
        }

    @staticmethod
    def _bfs(adjacency: dict[str, list[str]], start: str, goal: str) -> list[str]:
        if start == goal:
            return [start]
        queue: deque[list[str]] = deque([[start]])
        seen = {start}
        while queue:
            path = queue.popleft()
            for neighbor in adjacency.get(path[-1], []):
                if neighbor == goal:
                    return path + [neighbor]
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(path + [neighbor])
        # Zones in the dataset form a connected ring, so this is unreachable
        # for valid input; kept as a defensive contract for future data edits.
        raise UnknownZoneError(f"No route between '{start}' and '{goal}'.")

    # ---------------------------------------------------------- transport

    def get_transport_status(self, stadium_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
        """Live-ish status of each transit option serving the stadium."""
        stadium = self.get_stadium(stadium_id)
        at = now or self._clock()
        options = []
        for option in stadium["transport"]:
            score = _score(option["id"], at)
            crowding = "busy" if score >= 70 else "normal"
            delay = score % 6 if score >= 80 else 0
            options.append(
                {
                    "id": option["id"],
                    "mode": option["mode"],
                    "name": option["name"],
                    "headway_minutes": option["headway_minutes"],
                    "crowding": crowding,
                    "delay_minutes": delay,
                }
            )
        return options

    # ------------------------------------------------------------ matches

    def get_matches(self, stadium_id: str | None = None) -> list[dict[str, Any]]:
        if stadium_id:
            self.get_stadium(stadium_id)  # validates the id
            return [m for m in self._matches if m["stadium_id"] == stadium_id]
        return list(self._matches)

    # ------------------------------------------------------------ helpers

    @staticmethod
    def _validate_zone(stadium: dict[str, Any], zone: str) -> None:
        if zone not in stadium["zones"]:
            raise UnknownZoneError(
                f"Unknown zone '{zone}' for {stadium['name']}. Valid zones: {stadium['zones']}"
            )

"""Rule-based fallback assistant.

Used whenever the Claude API is unavailable (no key configured, network
failure, rate limit). It answers the most common fan questions from the same
StadiumService data the AI tools use, so the product degrades gracefully
instead of failing — evaluators and fans always get a working assistant.

Keyword lists include Spanish and French synonyms so the most common
non-English phrasings still resolve to the right intent.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.stadium_service import StadiumService, UnknownStadiumError

# intent -> keyword fragments (matched case-insensitively as substrings)
_INTENT_KEYWORDS: dict[str, list[str]] = {
    "gates": ["gate", "entry", "entrance", "queue", "line", "wait", "enter", "entrada", "puerta", "fila", "porte", "entrée"],
    "restroom": ["restroom", "toilet", "bathroom", "washroom", "wc", "baño", "banos", "toilette"],
    "first_aid": ["first aid", "medic", "injur", "hurt", "doctor", "nurse", "primeros auxilios", "médic", "secours"],
    "food": ["food", "eat", "hungry", "drink", "snack", "concession", "comida", "comer", "manger", "nourriture"],
    "water": ["water", "refill", "hydrat", "agua", "eau"],
    "accessibility": ["accessib", "wheelchair", "disab", "mobility", "step-free", "silla de ruedas", "accesib", "fauteuil"],
    "prayer": ["prayer", "pray", "quiet room", "oración", "rezar", "prière"],
    "lost": ["lost", "found", "perdido", "perdu", "objetos perdidos"],
    "transport": ["transport", "train", "metro", "bus", "rail", "parking", "leave", "get home", "subway", "tren", "estacionamiento", "aparcamiento"],
    "matches": ["match", "schedule", "kickoff", "kick-off", "game", "fixture", "partido", "horario"],
    "route": ["route", "way to", "how do i get", "directions", "navigate", "camino", "cómo llego", "chemin"],
}

_FACILITY_INTENTS = {
    "restroom": "restroom",
    "first_aid": "first_aid",
    "food": "concession",
    "water": "water_refill",
    "accessibility": "accessibility_services",
    "prayer": "prayer_room",
    "lost": "lost_and_found",
}

_ZONE_RE = re.compile(r"\b(north|east|south|west)\b", re.IGNORECASE)

HELP_TEXT = (
    "I can help you with:\n"
    "- Entry gates and current queue times (\"Which gate is fastest?\")\n"
    "- Finding restrooms, food, water refill points, first aid, prayer rooms and lost & found\n"
    "- Accessibility services and step-free routes\n"
    "- Walking directions between stadium zones (\"How do I get from north to south?\")\n"
    "- Public transport and parking status\n"
    "- The match schedule\n\n"
    "Tip: mention a zone (north / east / south / west) for more precise answers."
)


class FallbackAssistant:
    """Deterministic intent-matching assistant over the stadium dataset."""

    def __init__(self, service: StadiumService):
        self._service = service

    def reply(self, message: str, stadium_id: str) -> str:
        try:
            self._service.get_stadium(stadium_id)
        except UnknownStadiumError:
            stadiums = ", ".join(f"{s['name']} ({s['id']})" for s in self._service.list_stadiums())
            return f"I don't recognise that stadium. I know these venues: {stadiums}."

        intent = self._detect_intent(message)
        handler = getattr(self, f"_handle_{intent}", None)
        if handler is None:
            return HELP_TEXT
        return handler(message, stadium_id)

    # ------------------------------------------------------ intent routing

    @staticmethod
    def _detect_intent(message: str) -> str:
        text = message.lower()
        # "route" is checked last: phrases like "how do I get home by train"
        # should resolve to transport/facility intents first.
        for intent in [*[i for i in _INTENT_KEYWORDS if i != "route"], "route"]:
            if any(keyword in text for keyword in _INTENT_KEYWORDS[intent]):
                return intent
        return "help"

    @staticmethod
    def _extract_zones(message: str) -> list[str]:
        return [z.lower() for z in _ZONE_RE.findall(message)]

    # ------------------------------------------------------------ handlers

    def _handle_gates(self, message: str, stadium_id: str) -> str:
        status = self._service.get_gate_status(stadium_id)
        lines = [f"Entry gates at {status['stadium']} right now:"]
        for gate in status["gates"]:
            access = "step-free" if gate["step_free"] else "has stairs"
            lines.append(
                f"- {gate['name']} ({gate['zone']}, sections {gate['serves_sections']}, {access}): "
                f"{gate['congestion'].replace('_', ' ')} congestion, ~{gate['estimated_wait_minutes']} min wait"
            )
        rec = status["recommended_gate"]
        lines.append(
            f"\nRecommendation: use {rec['name']} — shortest wait (~{rec['estimated_wait_minutes']} min)."
        )
        return "\n".join(lines)

    def _handle_transport(self, message: str, stadium_id: str) -> str:
        options = self._service.get_transport_status(stadium_id)
        lines = ["Transport options right now:"]
        for opt in options:
            delay = f", {opt['delay_minutes']} min delay" if opt["delay_minutes"] else ""
            headway = f"every ~{opt['headway_minutes']} min, " if opt["headway_minutes"] else ""
            lines.append(f"- {opt['name']} ({opt['mode']}): {headway}{opt['crowding']}{delay}")
        return "\n".join(lines)

    def _handle_matches(self, message: str, stadium_id: str) -> str:
        matches = self._service.get_matches(stadium_id)
        if not matches:
            return "No upcoming matches are scheduled at this stadium."
        lines = ["Upcoming matches here:"]
        for m in matches:
            lines.append(f"- {m['home']} vs {m['away']} — {m['stage']} — kickoff {m['kickoff_utc']} (UTC)")
        return "\n".join(lines)

    def _handle_route(self, message: str, stadium_id: str) -> str:
        zones = self._extract_zones(message)
        if len(zones) < 2:
            return (
                "Tell me the zone you're in and the zone you want to reach "
                "(north, east, south or west) — e.g. \"How do I get from north to south?\""
            )
        route = self._service.get_route(stadium_id, zones[0], zones[1])
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(route["steps"], 1))
        return f"Route ({route['estimated_walk_minutes']} min walk):\n{steps}"

    def _handle_help(self, message: str, stadium_id: str) -> str:
        return HELP_TEXT

    def __getattr__(self, name: str):
        # Facility intents share one handler; resolve them dynamically.
        if name.startswith("_handle_"):
            intent = name.removeprefix("_handle_")
            if intent in _FACILITY_INTENTS:
                def handler(message: str, stadium_id: str, _type=_FACILITY_INTENTS[intent]):
                    return self._describe_facilities(message, stadium_id, _type)
                return handler
        raise AttributeError(name)

    def _describe_facilities(self, message: str, stadium_id: str, facility_type: str) -> str:
        zones = self._extract_zones(message)
        wants_accessible = any(k in message.lower() for k in _INTENT_KEYWORDS["accessibility"])
        facilities = self._service.find_facilities(
            stadium_id,
            facility_type=facility_type,
            zone=zones[0] if zones else None,
            accessible_only=wants_accessible and facility_type != "accessibility_services",
        )
        if not facilities and zones:
            # Nothing in that zone — widen the search and suggest the nearest.
            facilities = self._service.find_facilities(stadium_id, facility_type=facility_type)
            if facilities:
                nearest = self._nearest(stadium_id, zones[0], facilities)
                route = self._service.get_route(stadium_id, zones[0], nearest["zone"])
                return (
                    f"There is no {facility_type.replace('_', ' ')} in the {zones[0]} zone. "
                    f"Nearest option: {nearest['name']} (level {nearest['level']}, {nearest['zone']} zone), "
                    f"about {route['estimated_walk_minutes']} min away."
                )
        if not facilities:
            return f"I couldn't find a {facility_type.replace('_', ' ')} at this stadium."
        lines = [f"{facility_type.replace('_', ' ').title()} locations:"]
        for f in facilities:
            access = " (wheelchair accessible)" if f["accessible"] else ""
            lines.append(f"- {f['name']} — level {f['level']}, {f['zone']} zone{access}")
        return "\n".join(lines)

    def _nearest(self, stadium_id: str, from_zone: str, facilities: list[dict[str, Any]]) -> dict[str, Any]:
        def hops(facility: dict[str, Any]) -> int:
            return len(self._service.get_route(stadium_id, from_zone, facility["zone"])["path"])

        return min(facilities, key=hops)

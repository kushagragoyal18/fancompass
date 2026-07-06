"""Tool definitions exposed to Claude and their dispatch to the domain service.

Each tool maps 1:1 to a StadiumService method. Tool errors are returned as
structured JSON (never raised) so the model can recover gracefully — e.g. by
asking the fan which stadium they are at.
"""

from __future__ import annotations

import json
from typing import Any

from app.services.stadium_service import (
    StadiumService,
    UnknownStadiumError,
    UnknownZoneError,
)

_STADIUM_ID = {
    "type": "string",
    "description": "Stadium id, e.g. 'nynj', 'azteca', 'bcplace'. Use list_stadiums if unsure.",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_stadiums",
        "description": (
            "List all FIFA World Cup 2026 stadiums known to the system with their ids, "
            "names, cities and capacities. Call this first if the stadium is ambiguous."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_gate_status",
        "description": (
            "Get live congestion and estimated queue wait for every entry gate of a stadium, "
            "plus the recommended (fastest, step-free when tied) gate. Use for any question "
            "about entering, queues, or which gate to use."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"stadium_id": _STADIUM_ID},
            "required": ["stadium_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "find_facilities",
        "description": (
            "Find in-stadium facilities: restrooms, first aid, food (concession), water refill, "
            "accessibility services, prayer room, lost and found. Optionally filter by zone "
            "(north/east/south/west) or to wheelchair-accessible facilities only."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "stadium_id": _STADIUM_ID,
                "facility_type": {
                    "type": "string",
                    "enum": [
                        "restroom",
                        "first_aid",
                        "concession",
                        "water_refill",
                        "accessibility_services",
                        "prayer_room",
                        "lost_and_found",
                    ],
                },
                "zone": {"type": "string", "enum": ["north", "east", "south", "west"]},
                "accessible_only": {"type": "boolean"},
            },
            "required": ["stadium_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_route",
        "description": (
            "Get walking directions between two concourse zones of a stadium, with step-by-step "
            "instructions and an estimated walk time."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "stadium_id": _STADIUM_ID,
                "from_zone": {"type": "string", "enum": ["north", "east", "south", "west"]},
                "to_zone": {"type": "string", "enum": ["north", "east", "south", "west"]},
            },
            "required": ["stadium_id", "from_zone", "to_zone"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_transport_status",
        "description": (
            "Get current status (crowding, delays, headways) of public transport and parking "
            "options serving a stadium. Use for questions about getting to or leaving the venue."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"stadium_id": _STADIUM_ID},
            "required": ["stadium_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_matches",
        "description": "Get the upcoming World Cup 2026 match schedule, optionally for one stadium.",
        "input_schema": {
            "type": "object",
            "properties": {"stadium_id": _STADIUM_ID},
            "additionalProperties": False,
        },
    },
]


def execute_tool(service: StadiumService, name: str, args: dict[str, Any]) -> str:
    """Run a tool call against the domain service and return a JSON string."""
    try:
        if name == "list_stadiums":
            result: Any = service.list_stadiums()
        elif name == "get_gate_status":
            result = service.get_gate_status(args["stadium_id"])
        elif name == "find_facilities":
            result = service.find_facilities(
                args["stadium_id"],
                facility_type=args.get("facility_type"),
                zone=args.get("zone"),
                accessible_only=bool(args.get("accessible_only", False)),
            )
        elif name == "get_route":
            result = service.get_route(args["stadium_id"], args["from_zone"], args["to_zone"])
        elif name == "get_transport_status":
            result = service.get_transport_status(args["stadium_id"])
        elif name == "get_matches":
            result = service.get_matches(args.get("stadium_id"))
        else:
            return json.dumps({"error": f"Unknown tool '{name}'."})
    except (UnknownStadiumError, UnknownZoneError, KeyError) as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps(result, ensure_ascii=False)

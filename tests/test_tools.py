"""Tests for the AI tool dispatch layer."""

import json

from app.ai.tools import TOOL_DEFINITIONS, execute_tool


def test_tool_definitions_are_well_formed():
    names = [t["name"] for t in TOOL_DEFINITIONS]
    assert len(names) == len(set(names)), "tool names must be unique"
    for tool in TOOL_DEFINITIONS:
        assert tool["description"]
        assert tool["input_schema"]["type"] == "object"


def test_execute_list_stadiums(service):
    result = json.loads(execute_tool(service, "list_stadiums", {}))
    assert {s["id"] for s in result} == {"nynj", "azteca", "bcplace"}


def test_execute_gate_status(service):
    result = json.loads(execute_tool(service, "get_gate_status", {"stadium_id": "nynj"}))
    assert "recommended_gate" in result


def test_execute_find_facilities_with_filters(service):
    result = json.loads(
        execute_tool(
            service,
            "find_facilities",
            {"stadium_id": "bcplace", "facility_type": "restroom", "accessible_only": True},
        )
    )
    assert result and all(f["accessible"] for f in result)


def test_execute_route(service):
    result = json.loads(
        execute_tool(
            service,
            "get_route",
            {"stadium_id": "azteca", "from_zone": "north", "to_zone": "south"},
        )
    )
    assert result["path"][0] == "north" and result["path"][-1] == "south"


def test_execute_matches_without_stadium(service):
    result = json.loads(execute_tool(service, "get_matches", {}))
    assert len(result) == 4


def test_unknown_tool_returns_error_json(service):
    result = json.loads(execute_tool(service, "launch_fireworks", {}))
    assert "error" in result


def test_bad_stadium_returns_error_json_not_exception(service):
    result = json.loads(execute_tool(service, "get_gate_status", {"stadium_id": "narnia"}))
    assert "error" in result and "narnia" in result["error"]


def test_missing_required_arg_returns_error_json(service):
    result = json.loads(execute_tool(service, "get_route", {"stadium_id": "nynj"}))
    assert "error" in result

"""Unit tests for the deterministic domain logic."""

import pytest

from app.services.stadium_service import UnknownStadiumError, UnknownZoneError
from tests.conftest import FIXED_NOW


def test_list_stadiums_returns_all_venues(service):
    stadiums = service.list_stadiums()
    assert {s["id"] for s in stadiums} == {"nynj", "azteca", "bcplace"}
    assert all({"id", "name", "city", "capacity"} <= set(s) for s in stadiums)


def test_unknown_stadium_raises(service):
    with pytest.raises(UnknownStadiumError):
        service.get_stadium("nope")


def test_gate_status_shape_and_recommendation(service):
    status = service.get_gate_status("nynj", now=FIXED_NOW)
    assert len(status["gates"]) == 4
    for gate in status["gates"]:
        assert gate["congestion"] in {"low", "moderate", "high", "very_high"}
        assert gate["estimated_wait_minutes"] >= 2

    # Recommendation must be the (deterministic) minimum wait.
    min_wait = min(g["estimated_wait_minutes"] for g in status["gates"])
    assert status["recommended_gate"]["estimated_wait_minutes"] == min_wait


def test_gate_status_is_deterministic_for_fixed_time(service):
    a = service.get_gate_status("azteca", now=FIXED_NOW)
    b = service.get_gate_status("azteca", now=FIXED_NOW)
    assert a == b


def test_find_facilities_filters(service):
    restrooms = service.find_facilities("nynj", facility_type="restroom")
    assert restrooms and all(f["type"] == "restroom" for f in restrooms)

    north_only = service.find_facilities("nynj", facility_type="restroom", zone="north")
    assert all(f["zone"] == "north" for f in north_only)

    accessible = service.find_facilities("azteca", facility_type="restroom", accessible_only=True)
    assert all(f["accessible"] for f in accessible)


def test_find_facilities_unknown_zone_raises(service):
    with pytest.raises(UnknownZoneError):
        service.find_facilities("nynj", zone="basement")


def test_route_same_zone(service):
    route = service.get_route("nynj", "north", "north")
    assert route["path"] == ["north"]
    assert route["estimated_walk_minutes"] == 0


def test_route_adjacent_and_opposite_zones(service):
    adjacent = service.get_route("nynj", "north", "east")
    assert adjacent["path"] == ["north", "east"]
    assert adjacent["estimated_walk_minutes"] == 4

    opposite = service.get_route("nynj", "north", "south")
    assert len(opposite["path"]) == 3  # ring topology: one intermediate zone
    assert opposite["path"][0] == "north" and opposite["path"][-1] == "south"
    assert opposite["estimated_walk_minutes"] == 8
    assert len(opposite["steps"]) == len(opposite["path"]) + 1


def test_route_unknown_zone_raises(service):
    with pytest.raises(UnknownZoneError):
        service.get_route("nynj", "north", "moon")


def test_transport_status_shape(service):
    options = service.get_transport_status("bcplace", now=FIXED_NOW)
    assert len(options) == 3
    for opt in options:
        assert opt["crowding"] in {"normal", "busy"}
        assert opt["delay_minutes"] >= 0


def test_matches_filtered_by_stadium(service):
    all_matches = service.get_matches()
    nynj = service.get_matches("nynj")
    assert len(all_matches) >= len(nynj) >= 1
    assert all(m["stadium_id"] == "nynj" for m in nynj)


def test_matches_unknown_stadium_raises(service):
    with pytest.raises(UnknownStadiumError):
        service.get_matches("nowhere")

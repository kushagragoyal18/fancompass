"""Tests for the rule-based fallback assistant (offline mode)."""

import pytest

from app.ai.fallback import FallbackAssistant


@pytest.fixture()
def bot(service) -> FallbackAssistant:
    return FallbackAssistant(service)


def test_unknown_stadium_lists_known_venues(bot):
    reply = bot.reply("Which gate is fastest?", "atlantis")
    assert "don't recognise" in reply
    assert "nynj" in reply


def test_gate_intent_returns_recommendation(bot):
    reply = bot.reply("Which gate has the shortest queue?", "nynj")
    assert "Recommendation" in reply
    assert "Gate" in reply
    assert "min wait" in reply


def test_gate_intent_in_spanish(bot):
    reply = bot.reply("¿Qué puerta tiene menos fila?", "azteca")
    assert "Recommendation" in reply  # replies in English, but intent resolves


def test_restroom_intent(bot):
    reply = bot.reply("Where is the nearest restroom?", "nynj")
    assert "Restroom" in reply
    assert "zone" in reply


def test_restroom_intent_french_keyword(bot):
    reply = bot.reply("Où sont les toilettes ?", "bcplace")
    assert "Restroom" in reply


def test_accessibility_intent(bot):
    reply = bot.reply("I use a wheelchair, where can I get help?", "nynj")
    assert "Accessibility" in reply


def test_first_aid_intent(bot):
    reply = bot.reply("I need first aid", "bcplace")
    assert "First Aid" in reply


def test_food_intent_with_zone_filter(bot):
    reply = bot.reply("Where can I eat near the east zone?", "nynj")
    assert "East Plaza" in reply


def test_facility_missing_in_zone_suggests_nearest(bot):
    # nynj has no concession in the north zone -> should widen and route.
    reply = bot.reply("Where can I get food in the north zone?", "nynj")
    assert "no concession in the north zone" in reply
    assert "min away" in reply


def test_transport_intent(bot):
    reply = bot.reply("How do I get home by train?", "nynj")
    assert "Transport options" in reply


def test_matches_intent(bot):
    reply = bot.reply("What matches are scheduled here?", "azteca")
    assert "Mexico" in reply and "Portugal" in reply


def test_route_intent_with_zones(bot):
    reply = bot.reply("How do I get from north to south?", "nynj")
    assert "Route" in reply
    assert "min walk" in reply


def test_route_intent_without_zones_asks_for_them(bot):
    reply = bot.reply("Give me directions please", "nynj")
    assert "north, east, south or west" in reply


def test_unmatched_message_returns_help(bot):
    reply = bot.reply("Tell me a joke about penguins", "nynj")
    assert "I can help you with" in reply

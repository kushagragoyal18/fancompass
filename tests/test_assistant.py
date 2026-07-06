"""Tests for the assistant orchestration layer, with the Anthropic API mocked."""

from types import SimpleNamespace

from app.ai.assistant import StadiumAssistant
from app.config import Settings


def _text_block(text):
    return SimpleNamespace(type="text", text=text)


def _tool_block(block_id, name, args):
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=args)


class FakeClaudeClient:
    """Scripted stand-in for anthropic.Anthropic — returns queued responses."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self._responses.pop(0)


def _make_assistant(service, responses):
    client = FakeClaudeClient(responses)
    assistant = StadiumAssistant(service, settings=Settings(), client=client)
    return assistant, client


def test_no_client_uses_fallback(service):
    assistant = StadiumAssistant(service, settings=Settings())
    assert not assistant.ai_enabled
    result = assistant.chat("Which gate is fastest?", stadium_id="nynj")
    assert result["source"] == "fallback"
    assert "Recommendation" in result["reply"]


def test_plain_text_response_passthrough(service):
    assistant, client = _make_assistant(
        service,
        [SimpleNamespace(stop_reason="end_turn", content=[_text_block("Use Gate A!")])],
    )
    result = assistant.chat("Which gate?", stadium_id="nynj")
    assert result == {"reply": "Use Gate A!", "source": "claude"}
    # Stadium context is injected into the user turn.
    sent = client.requests[0]["messages"][-1]["content"]
    assert "stadium_id='nynj'" in sent


def test_tool_use_loop_executes_tool_and_returns_final_text(service):
    tool_turn = SimpleNamespace(
        stop_reason="tool_use",
        content=[
            _text_block("Checking gates…"),
            _tool_block("toolu_1", "get_gate_status", {"stadium_id": "nynj"}),
        ],
    )
    final_turn = SimpleNamespace(
        stop_reason="end_turn", content=[_text_block("Gate B is fastest.")]
    )
    assistant, client = _make_assistant(service, [tool_turn, final_turn])

    result = assistant.chat("Fastest gate?", stadium_id="nynj")

    assert result == {"reply": "Gate B is fastest.", "source": "claude"}
    # Second request must contain the tool result matched by tool_use_id.
    second = client.requests[1]["messages"]
    tool_results = second[-1]["content"]
    assert tool_results[0]["type"] == "tool_result"
    assert tool_results[0]["tool_use_id"] == "toolu_1"
    assert "recommended_gate" in tool_results[0]["content"]


def test_api_error_falls_back(service):
    class ExplodingClient:
        class messages:  # noqa: N801 — mimics SDK attribute shape
            @staticmethod
            def create(**kwargs):
                raise RuntimeError("boom")

    assistant = StadiumAssistant(service, settings=Settings(), client=ExplodingClient())
    result = assistant.chat("Where is first aid?", stadium_id="bcplace")
    assert result["source"] == "fallback"
    assert "First Aid" in result["reply"]


def test_history_is_forwarded(service):
    assistant, client = _make_assistant(
        service,
        [SimpleNamespace(stop_reason="end_turn", content=[_text_block("ok")])],
    )
    history = [
        {"role": "user", "content": "hola"},
        {"role": "assistant", "content": "¡Hola! ¿En qué te ayudo?"},
    ]
    assistant.chat("¿Dónde está el baño?", history=history, stadium_id="azteca")
    sent = client.requests[0]["messages"]
    assert len(sent) == 3
    assert sent[0]["content"] == "hola"

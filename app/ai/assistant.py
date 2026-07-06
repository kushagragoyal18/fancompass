"""Claude-powered stadium assistant with graceful degradation.

Runs a manual tool-use loop against the Anthropic Messages API: Claude decides
which stadium-operations tools to call (gate status, facilities, routing,
transport, schedule), the results are fed back, and the final natural-language
answer is returned in the fan's own language.

If no API key is configured — or any API call fails — the request is answered
by the deterministic rule-based FallbackAssistant instead, so the product
never hard-fails in front of a fan.
"""

from __future__ import annotations

import logging
from typing import Any

from app.ai.fallback import FallbackAssistant
from app.ai.tools import TOOL_DEFINITIONS, execute_tool
from app.config import Settings, get_settings
from app.services.stadium_service import StadiumService

logger = logging.getLogger(__name__)

_MAX_TOOL_ITERATIONS = 6
_MAX_TOKENS = 1024

SYSTEM_PROMPT = """\
You are FanCompass, the official in-stadium assistant for the FIFA World Cup 2026.
You help fans, volunteers and venue staff with navigation, entry gates, crowd
levels, accessibility, facilities, public transport and the match schedule.

Rules:
- Always answer in the same language the user writes in (fans come from all over the world).
- Use the provided tools for any factual question about gates, facilities, routes,
  transport or matches — never invent stadium data. If the stadium is unclear, ask or
  use list_stadiums.
- Prioritise accessibility: when a fan mentions a wheelchair, reduced mobility or a
  disability, prefer step-free gates and wheelchair-accessible facilities.
- For medical emergencies: give the nearest first-aid location AND tell the fan to
  alert the nearest steward or security staff immediately. Do not give medical advice.
- Be concise and practical: lead with the direct answer (gate name, location, route),
  then at most one or two supporting details such as wait time or walk time.
- If asked about anything unrelated to the tournament or venue operations, politely
  redirect to what you can help with.

The current stadium context (if provided by the app) is authoritative unless the fan
says otherwise.
"""


class StadiumAssistant:
    """Answers fan questions with Claude + tools, or the rule-based fallback."""

    def __init__(
        self,
        service: StadiumService,
        settings: Settings | None = None,
        client: Any | None = None,
    ):
        self._service = service
        self._settings = settings or get_settings()
        self._fallback = FallbackAssistant(service)
        self._client = client
        if self._client is None and self._settings.ai_enabled:
            # Imported lazily so the app (and tests) run without the key set.
            import anthropic

            self._client = anthropic.Anthropic(api_key=self._settings.anthropic_api_key)

    @property
    def ai_enabled(self) -> bool:
        return self._client is not None

    def chat(
        self,
        message: str,
        history: list[dict[str, str]] | None = None,
        stadium_id: str = "nynj",
    ) -> dict[str, str]:
        """Answer one fan message.

        Returns {"reply": str, "source": "claude" | "fallback"}.
        """
        if self._client is None:
            return {"reply": self._fallback.reply(message, stadium_id), "source": "fallback"}
        try:
            reply = self._chat_with_claude(message, history or [], stadium_id)
            return {"reply": reply, "source": "claude"}
        except Exception:
            # Any API failure (auth, rate limit, network) degrades gracefully.
            logger.exception("Claude request failed; using rule-based fallback")
            return {"reply": self._fallback.reply(message, stadium_id), "source": "fallback"}

    # ------------------------------------------------------------ internals

    def _chat_with_claude(
        self, message: str, history: list[dict[str, str]], stadium_id: str
    ) -> str:
        context = f"[App context: the fan is currently at stadium_id='{stadium_id}'.]\n\n"
        messages: list[dict[str, Any]] = [
            {"role": turn["role"], "content": turn["content"]} for turn in history
        ]
        messages.append({"role": "user", "content": context + message})

        for _ in range(_MAX_TOOL_ITERATIONS):
            response = self._client.messages.create(
                model=self._settings.model,
                max_tokens=_MAX_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": SYSTEM_PROMPT,
                        # The system prompt + tool definitions are identical on
                        # every request, so cache them.
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                thinking={"type": "adaptive"},
                tools=TOOL_DEFINITIONS,
                messages=messages,
            )

            if response.stop_reason != "tool_use":
                return self._extract_text(response)

            # Execute every requested tool and return all results in ONE user turn.
            messages.append({"role": "assistant", "content": response.content})
            tool_results = [
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": execute_tool(self._service, block.name, dict(block.input)),
                }
                for block in response.content
                if block.type == "tool_use"
            ]
            messages.append({"role": "user", "content": tool_results})

        return (
            "Sorry — that request needed more lookups than I can do in one go. "
            "Could you ask a more specific question?"
        )

    @staticmethod
    def _extract_text(response: Any) -> str:
        parts = [block.text for block in response.content if block.type == "text"]
        return "\n".join(parts).strip() or "Sorry, I couldn't produce an answer. Please try again."

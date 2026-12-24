"""The only module that calls the LLM.

It performs one job: turn a message into structured understanding. It never
computes prices, quantities or stock, and it never writes a reply. Any failure
(timeout, API error, unusable output) is raised as ``UnderstandingError`` so the
agent can answer with a short apology instead of crashing.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from openai import OpenAI

from app.config import get_settings
from app.piolet.prompts import build_messages
from app.piolet.understanding import Understanding

logger = logging.getLogger(__name__)


class UnderstandingError(Exception):
    """Raised when the LLM call fails, times out or returns unusable output."""


def understand(
    text: str,
    history: Sequence[Mapping[str, str]] | None = None,
    active_quote: str | None = None,
) -> Understanding:
    """Return the structured understanding of one message.

    ``history`` is the last few messages of the conversation (both directions) and
    ``active_quote`` is the rendered active quote, used as context. Raises
    ``UnderstandingError`` on any failure.
    """
    settings = get_settings()
    if not settings.openai_api_key:
        raise UnderstandingError("OPENAI_API_KEY is not configured")

    client = OpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds)
    messages = build_messages(history or [], active_quote, text)

    try:
        completion = client.chat.completions.parse(
            model=settings.llm_model,
            messages=messages,
            response_format=Understanding,
            reasoning_effort=settings.llm_reasoning_effort,
        )
    except Exception as exc:  # noqa: BLE001 - any failure becomes a clean apology
        raise UnderstandingError(str(exc)) from exc

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise UnderstandingError("the model returned no structured output")
    return parsed

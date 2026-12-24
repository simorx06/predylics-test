"""Exercise 1 (PIOLET) flow: the LangGraph agent wired to WhatsApp text.

Phase 4 handles text only; voice notes arrive in phase 5. The agent understands
the message with the LLM and computes everything with the phase 3 service. The
handler records both directions in the ``messages`` table so the next turn has
the bot's last reply as context. A failure anywhere is logged and answered with a
short apology; the handler never crashes the background task.
"""

from __future__ import annotations

import logging

from app.core.db import get_sessionmaker
from app.piolet import agent, audit, templates
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.webhook import IncomingMessage

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 10


def _reply(client: WhatsAppClient, message: IncomingMessage, body: str) -> None:
    """Send a text reply; a failed reply must never crash the handler."""
    try:
        client.send_text(message.phone_number_id, message.wa_id, body)
    except Exception:  # noqa: BLE001 - log and continue
        logger.exception("failed to send text reply to %s", message.wa_id)


def handle_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Handle one inbound PIOLET message."""
    text = (message.text or "").strip()

    # Fast liveness check, no LLM.
    if text.lower() == "ping":
        _reply(client, message, "pong")
        return

    if message.type != "text" or not text:
        # Phase 4 handles text only; voice notes arrive in phase 5.
        logger.info("piolet ignoring non-text message of type %r", message.type)
        return

    session = get_sessionmaker()()
    try:
        history = audit.recent_messages(session, message.wa_id, HISTORY_LIMIT)
        audit.record_message(session, message.wa_id, "in", "text", text=text)
        agent.run_agent(
            session,
            message.wa_id,
            message.phone_number_id,
            text,
            history,
            client,
        )
    except Exception:  # noqa: BLE001 - never crash the background task
        logger.exception("piolet agent failed for %s", message.wa_id)
        _reply(client, message, templates.llm_failed())
    finally:
        session.close()

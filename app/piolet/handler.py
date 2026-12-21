"""Exercise 1 (PIOLET) flow. Phase 1 only implements a ping/pong stub."""

from __future__ import annotations

import logging

from app.whatsapp.client import WhatsAppClient
from app.whatsapp.webhook import IncomingMessage

logger = logging.getLogger(__name__)


def handle_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Handle one PIOLET message.

    Phase 1 only replies "pong" to "ping"; everything else is ignored until the
    business logic (phase 3) and the agent (phase 4) are wired in.
    """
    text = (message.text or "").strip().lower()
    if text == "ping":
        client.send_text(message.phone_number_id, message.wa_id, "pong")
        return

    logger.info("piolet phase-1 stub ignoring message: %r", message.text)

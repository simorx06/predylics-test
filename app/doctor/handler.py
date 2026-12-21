"""Exercise 2 (doctor) flow. Not implemented until phase 2."""

from __future__ import annotations

import logging

from app.whatsapp.client import WhatsAppClient
from app.whatsapp.webhook import IncomingMessage

logger = logging.getLogger(__name__)


def handle_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Placeholder handler. Real relay logic arrives in phase 2."""
    logger.info("doctor flow not implemented yet (phase 2); message %s", message.message_id)

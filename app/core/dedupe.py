"""Deduplication of inbound WhatsApp messages.

Meta retries webhooks, so the same message id can arrive more than once. The
unique index on ``processed_messages.wa_message_id`` makes this safe even under
concurrent delivery.
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.models import ProcessedMessage


def mark_processed(session: Session, wa_message_id: str) -> bool:
    """Record a message id and return True if it is new.

    Returns False when the id was already processed (or was just inserted by a
    concurrent request through the unique constraint).
    """
    if not wa_message_id:
        # Without an id we cannot dedupe; treat as new to avoid dropping it.
        return True

    existing = (
        session.query(ProcessedMessage)
        .filter(ProcessedMessage.wa_message_id == wa_message_id)
        .first()
    )
    if existing is not None:
        return False

    session.add(ProcessedMessage(wa_message_id=wa_message_id))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return False
    return True

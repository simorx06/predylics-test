"""Audit trail: record inbound and outbound messages."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.models import Message


def record_message(
    session: Session,
    wa_id: str,
    direction: str,
    type: str,
    text: str | None = None,
    transcript: str | None = None,
) -> Message:
    """Append one message to the audit trail."""
    message = Message(wa_id=wa_id, direction=direction, type=type, text=text, transcript=transcript)
    session.add(message)
    session.commit()
    return message

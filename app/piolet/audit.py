"""Audit trail: record inbound and outbound messages and read recent context."""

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


def recent_messages(session: Session, wa_id: str, limit: int = 10) -> list[dict[str, str]]:
    """Return the last ``limit`` messages of a conversation, oldest first.

    Both directions are included, so the context for the next turn contains the
    bot's last reply as well as the customer's messages.
    """
    rows = (
        session.query(Message)
        .filter(Message.wa_id == wa_id)
        .order_by(Message.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "direction": row.direction,
            "type": row.type,
            "text": row.text or row.transcript or "",
        }
        for row in reversed(rows)
    ]

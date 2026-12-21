"""Deduplication on the WhatsApp message id."""

from __future__ import annotations

from app.core.db import get_sessionmaker
from app.core.dedupe import mark_processed


def test_same_message_id_is_processed_once() -> None:
    session = get_sessionmaker()()
    try:
        assert mark_processed(session, "wamid.DUPLICATE") is True
        assert mark_processed(session, "wamid.DUPLICATE") is False
    finally:
        session.close()


def test_different_message_ids_are_both_new() -> None:
    session = get_sessionmaker()()
    try:
        assert mark_processed(session, "wamid.A") is True
        assert mark_processed(session, "wamid.B") is True
    finally:
        session.close()

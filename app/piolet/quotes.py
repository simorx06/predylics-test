"""Quote persistence: numbering per conversation, supersede, cancel, render."""

from __future__ import annotations

import json
from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Quote
from app.piolet.pricing import QuoteLine
from app.piolet.templates import render_quote

ACTIVE = "active"
SUPERSEDED = "superseded"
CANCELLED = "cancelled"
ACCEPTED = "accepted"


def next_quote_number(session: Session, wa_id: str) -> int:
    """Next quote number for a conversation (numbers never go down)."""
    current = session.scalar(select(func.max(Quote.number)).where(Quote.wa_id == wa_id))
    return (current or 0) + 1


def get_active_quote(session: Session, wa_id: str) -> Quote | None:
    """Return the single active quote for a conversation, if any."""
    return session.scalar(select(Quote).where(Quote.wa_id == wa_id, Quote.status == ACTIVE))


def get_quote_by_number(session: Session, wa_id: str, number: int) -> Quote | None:
    return session.scalar(select(Quote).where(Quote.wa_id == wa_id, Quote.number == number))


def lines_from_quote(quote: Quote) -> list[QuoteLine]:
    return [QuoteLine(**line) for line in json.loads(quote.lines_json)]


def _serialise(lines: list[QuoteLine]) -> str:
    return json.dumps([asdict(line) for line in lines], ensure_ascii=False)


def supersede_active(session: Session, wa_id: str) -> Quote | None:
    """Mark the active quote as superseded and return it."""
    active = get_active_quote(session, wa_id)
    if active is not None:
        active.status = SUPERSEDED
    return active


def create_quote(session: Session, wa_id: str, lines: list[QuoteLine]) -> Quote:
    """Supersede the active quote and store a new numbered one."""
    previous = supersede_active(session, wa_id)
    quote = Quote(
        wa_id=wa_id,
        number=next_quote_number(session, wa_id),
        status=ACTIVE,
        lines_json=_serialise(lines),
        total_cents=sum(line.total_cents for line in lines),
        replaces_quote_id=previous.id if previous is not None else None,
    )
    session.add(quote)
    session.commit()
    return quote


def cancel_active(session: Session, wa_id: str) -> Quote | None:
    """Cancel the active quote; nothing is reserved."""
    active = get_active_quote(session, wa_id)
    if active is None:
        return None
    active.status = CANCELLED
    session.commit()
    return active


def render(session: Session, quote: Quote) -> str:
    """Render a quote, resolving the replaced quote's number if any."""
    replaces = None
    if quote.replaces_quote_id is not None:
        previous = session.get(Quote, quote.replaces_quote_id)
        if previous is not None:
            replaces = previous.number
    return render_quote(quote.number, lines_from_quote(quote), quote.total_cents, replaces)


def merge_lines(existing: list[QuoteLine], new: list[QuoteLine]) -> list[QuoteLine]:
    """Add new lines to existing ones; the same ref adds to its quantity."""
    merged = list(existing)
    for line in new:
        for index, current in enumerate(merged):
            if current.ref == line.ref:
                merged[index] = _add_lines(current, line)
                break
        else:
            merged.append(line)
    return merged


def _add_lines(first: QuoteLine, second: QuoteLine) -> QuoteLine:
    pieces = first.pieces + second.pieces
    requested = None
    if first.requested_m2 is not None and second.requested_m2 is not None:
        requested = first.requested_m2 + second.requested_m2
    covered = pieces * first.surface_m2 if requested is not None else None
    return QuoteLine(
        ref=first.ref,
        name=first.name,
        pieces=pieces,
        unit_price_cents=first.unit_price_cents,
        surface_m2=first.surface_m2,
        requested_m2=requested,
        covered_m2=covered,
    )

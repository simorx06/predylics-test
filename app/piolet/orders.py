"""Validation, atomic stock reservation and order creation."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.models import Order, Product, Quote
from app.piolet import quotes
from app.piolet.pricing import QuoteLine
from app.piolet.templates import (
    already_confirmed,
    confirmed,
    no_active_quote,
    refuse_validation,
    render_order_summary,
    stock_changed,
    stock_insufficient_on_validation,
)


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of a validation attempt."""

    status: str  # confirmed | already_validated | refused | insufficient_stock
    order: Order | None
    message: str


def reserve_stock(session: Session, lines: list[QuoteLine]) -> bool:
    """Atomically reserve stock for every line; all-or-nothing.

    Uses the SPEC's conditional update so two concurrent validations cannot
    oversell: ``UPDATE products SET stock = stock - :q WHERE ref = :r AND stock >= :q``.
    If any line fails, the whole transaction is rolled back.
    """
    for line in lines:
        result = session.execute(
            update(Product)
            .where(Product.ref == line.ref, Product.stock >= line.pieces)
            .values(stock=Product.stock - line.pieces)
        )
        if result.rowcount != 1:
            session.rollback()
            return False
    return True


def generate_order_reference(order_id: int) -> str:
    return f"CMD-{order_id:06d}"


def _existing_order(session: Session, quote: Quote) -> Order | None:
    return session.scalar(select(Order).where(Order.quote_id == quote.id))


def first_short_line(session: Session, lines: list[QuoteLine]) -> QuoteLine | None:
    """Return the first line whose stock is insufficient, if any."""
    for line in lines:
        product = session.get(Product, line.ref)
        if product is None or product.stock < line.pieces:
            return line
    return None


def _already_validated(session: Session, quote: Quote) -> ValidationResult:
    order = _existing_order(session, quote)
    reference = order.reference if order is not None else "?"
    return ValidationResult("already_validated", order, already_confirmed(reference))


def validate_quote(session: Session, wa_id: str, quote_number: int | None) -> ValidationResult:
    """Validate a quote: re-check stock, reserve it, create one order.

    A duplicate validation of an accepted quote returns the existing order and
    reserves nothing. A superseded or cancelled number is refused and points to
    the active quote.
    """
    active = quotes.get_active_quote(session, wa_id)

    if quote_number is not None:
        target = quotes.get_quote_by_number(session, wa_id, quote_number)
        if target is None:
            if active is not None:
                return ValidationResult(
                    "refused", None, refuse_validation(quote_number, active.number)
                )
            return ValidationResult("refused", None, no_active_quote())
        if target.status == quotes.ACCEPTED:
            return _already_validated(session, target)
        if target.status != quotes.ACTIVE:
            if active is not None:
                return ValidationResult(
                    "refused", None, refuse_validation(quote_number, active.number)
                )
            return ValidationResult("refused", None, no_active_quote())
        quote = target
    else:
        if active is None:
            return ValidationResult("refused", None, no_active_quote())
        quote = active

    if quote.status == quotes.ACCEPTED:
        return _already_validated(session, quote)

    lines = quotes.lines_from_quote(quote)
    if not reserve_stock(session, lines):
        short = first_short_line(session, lines)
        if short is not None:
            product = session.get(Product, short.ref)
            available = product.stock if product is not None else 0
            return ValidationResult(
                "insufficient_stock", None, stock_insufficient_on_validation(short.ref, available)
            )
        return ValidationResult("insufficient_stock", None, stock_changed())

    quote.status = quotes.ACCEPTED
    order = Order(reference="", quote_id=quote.id, wa_id=wa_id, status="confirmed")
    session.add(order)
    session.flush()
    order.reference = generate_order_reference(order.id)
    session.commit()

    summary = render_order_summary(lines, quote.total_cents)
    return ValidationResult("confirmed", order, confirmed(order.reference, summary))

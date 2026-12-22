"""Validation, atomic reservation, duplicate validation, insufficient stock."""

from __future__ import annotations

from sqlalchemy import select

from app.core.models import Order, Product
from app.piolet import orders, quotes
from app.piolet.catalog import load_catalog
from app.piolet.pricing import compute_line


def _line(ref, quantity, unit):
    return compute_line(load_catalog(force=True).by_ref[ref], quantity, unit)


def _stock(session, ref):
    return session.get(Product, ref).stock


def test_validation_reserves_stock_and_creates_one_order(piolet_session):
    wa = "+212600000010"
    quotes.create_quote(piolet_session, wa, [_line("HYD", 5, "pieces")])
    result = orders.validate_quote(piolet_session, wa, 1)
    assert result.status == "confirmed"
    assert result.order is not None
    assert result.order.reference == f"CMD-{result.order.id:06d}"
    assert _stock(piolet_session, "HYD") == 7
    assert "Votre commande est confirmée !" in result.message
    assert len(piolet_session.scalars(select(Order)).all()) == 1


def test_duplicate_validation_creates_nothing(piolet_session):
    wa = "+212600000011"
    quotes.create_quote(piolet_session, wa, [_line("HYD", 5, "pieces")])
    orders.validate_quote(piolet_session, wa, 1)
    second = orders.validate_quote(piolet_session, wa, 1)
    assert second.status == "already_validated"
    assert _stock(piolet_session, "HYD") == 7
    assert len(piolet_session.scalars(select(Order)).all()) == 1


def test_validating_superseded_quote_is_refused(piolet_session):
    wa = "+212600000012"
    quotes.create_quote(piolet_session, wa, [_line("STD", 7, "m2")])
    quotes.create_quote(piolet_session, wa, [_line("HYD", 5, "pieces")])
    result = orders.validate_quote(piolet_session, wa, 1)
    assert result.status == "refused"
    assert "devis 2" in result.message
    assert _stock(piolet_session, "HYD") == 12


def test_insufficient_stock_rolls_back(piolet_session):
    wa = "+212600000013"
    lines = [_line("STD", 3, "pieces"), _line("HYD", 99, "pieces")]
    quote = quotes.create_quote(piolet_session, wa, lines)
    result = orders.validate_quote(piolet_session, wa, quote.number)
    assert result.status == "insufficient_stock"
    assert _stock(piolet_session, "STD") == 40
    assert _stock(piolet_session, "HYD") == 12

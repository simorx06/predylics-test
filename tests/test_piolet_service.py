"""Service-level clarification, stock and cancel cases."""

from __future__ import annotations

from app.piolet import service


def test_des_plaques_asks_which(piolet_catalog):
    result = service.resolve_request(
        [{"product_hint": "des plaques", "quantity": 7, "unit": "m2"}], piolet_catalog
    )
    assert result.status == "needs_clarification"
    assert "Quelle plaque" in result.message


def test_hydrofuge_alone_asks_format(piolet_catalog):
    result = service.resolve_request(
        [{"product_hint": "hydrofuge", "quantity": 5, "unit": "pieces"}], piolet_catalog
    )
    assert result.status == "needs_clarification"
    assert "grand format" in result.message
    assert "compacte" in result.message


def test_number_without_unit_asks(piolet_catalog):
    result = service.resolve_request(
        [{"product_hint": "standard", "quantity": 7, "unit": None}], piolet_catalog
    )
    assert result.status == "needs_unit"
    assert result.message == "7 plaques ou 7 m² ?"


def test_unknown_product_lists_catalogue(piolet_catalog):
    result = service.resolve_request(
        [{"product_hint": "ciment", "quantity": 1, "unit": "pieces"}], piolet_catalog
    )
    assert result.status == "unknown_product"
    assert "catalogue" in result.message


def test_cancel_reserves_nothing(piolet_session, piolet_catalog):
    wa = "+212600000030"
    resolved = service.resolve_request(
        [{"product_hint": "standard", "quantity": 7, "unit": "m2"}], piolet_catalog
    )
    service.build_quote(piolet_session, wa, resolved.lines, catalog=piolet_catalog)
    result = service.cancel_quote(piolet_session, wa)
    assert result.status == "cancelled"
    assert "annulé" in result.message
    assert service.get_active_quote(piolet_session, wa) is None

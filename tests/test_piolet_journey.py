"""Scripted end-to-end of the exact test journey (service level, no LLM)."""

from __future__ import annotations

from app.core.models import Product
from app.piolet import service


def test_exact_journey(piolet_session, piolet_catalog):
    wa = "+212600000020"

    # "7 m² standard"
    first = service.resolve_request(
        [{"product_hint": "standard", "quantity": 7, "unit": "m2"}], piolet_catalog
    )
    assert first.status == "ok"
    quote1 = service.build_quote(piolet_session, wa, first.lines, catalog=piolet_catalog)
    assert quote1.status == "quoted"
    assert "Devis 1 •" in quote1.message
    assert "27,60 €" in quote1.message

    # "Non, finalement cinq plaques hydrofuges grand format"
    second = service.resolve_request(
        [{"product_hint": "hydrofuge grand format", "quantity": 5, "unit": "pieces"}],
        piolet_catalog,
    )
    assert second.status == "ok"
    quote2 = service.build_quote(piolet_session, wa, second.lines, catalog=piolet_catalog)
    assert "Devis 2 • Remplace le devis 1." in quote2.message
    assert "74,00 €" in quote2.message

    # "Je valide le devis 2"
    result = service.validate_quote(piolet_session, wa, 2)
    assert result.status == "confirmed"
    assert "Votre commande est confirmée !" in result.message
    assert result.order is not None
    assert result.order.reference in result.message
    assert piolet_session.get(Product, "HYD").stock == 7


def test_add_mode_merges_same_product(piolet_session, piolet_catalog):
    wa = "+212600000021"
    first = service.resolve_request(
        [{"product_hint": "standard", "quantity": 7, "unit": "m2"}], piolet_catalog
    )
    service.build_quote(piolet_session, wa, first.lines, catalog=piolet_catalog)

    extra = service.resolve_request(
        [{"product_hint": "standard", "quantity": 2, "unit": "pieces"}], piolet_catalog
    )
    result = service.build_quote(
        piolet_session, wa, extra.lines, mode="add", catalog=piolet_catalog
    )
    assert result.status == "quoted"
    assert result.quote.total_cents == 5 * 920
    assert result.message.count("Plaque standard") == 1


def test_fifteen_hyd_offers_alternative(piolet_session, piolet_catalog):
    wa = "+212600000022"
    resolved = service.resolve_request(
        [{"product_hint": "hydrofuge grand format", "quantity": 15, "unit": "pieces"}],
        piolet_catalog,
    )
    result = service.build_quote(piolet_session, wa, resolved.lines, catalog=piolet_catalog)
    assert result.status == "insufficient_stock"
    assert "12 HYD + 6 MINI" in result.message
    assert "9 m²" in result.message

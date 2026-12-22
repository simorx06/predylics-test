"""Quote numbering, supersede, cancel and exact templates."""

from __future__ import annotations

from app.piolet import quotes
from app.piolet.catalog import load_catalog
from app.piolet.pricing import compute_line


def _line(ref, quantity, unit):
    return compute_line(load_catalog(force=True).by_ref[ref], quantity, unit)


def test_quote_one_matches_spec(piolet_session):
    quote = quotes.create_quote(piolet_session, "+212600000001", [_line("STD", 7, "m2")])
    assert quote.number == 1
    assert quote.total_cents == 2760
    assert quotes.render(piolet_session, quote) == (
        "Devis 1 • Plaque standard (STD), 3 pièces à 9,20 € chacune "
        "(7 m² demandés → 9 m² couverts). Total à payer 27,60 €. "
        "Pour commander, écrivez ou dites « Je valide le devis 1 ». "
        "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
    )


def test_quote_two_supersedes_and_matches_spec(piolet_session):
    wa = "+212600000002"
    quotes.create_quote(piolet_session, wa, [_line("STD", 7, "m2")])
    second = quotes.create_quote(piolet_session, wa, [_line("HYD", 5, "pieces")])
    assert second.number == 2
    assert quotes.render(piolet_session, second) == (
        "Devis 2 • Remplace le devis 1. Plaque hydrofuge grand format (HYD), "
        "5 pièces à 14,80 € chacune. Total à payer 74,00 €. "
        "Pour commander, écrivez ou dites « Je valide le devis 2 ». "
        "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
    )
    assert quotes.get_active_quote(piolet_session, wa).number == 2
    assert quotes.get_quote_by_number(piolet_session, wa, 1).status == "superseded"


def test_change_of_mind_twice_gives_quote_three(piolet_session):
    wa = "+212600000003"
    quotes.create_quote(piolet_session, wa, [_line("STD", 7, "m2")])
    quotes.create_quote(piolet_session, wa, [_line("HYD", 5, "pieces")])
    third = quotes.create_quote(piolet_session, wa, [_line("STD", 7, "m2")])
    assert third.number == 3
    assert "Remplace le devis 2." in quotes.render(piolet_session, third)


def test_cancel_active(piolet_session):
    wa = "+212600000004"
    quotes.create_quote(piolet_session, wa, [_line("STD", 7, "m2")])
    cancelled = quotes.cancel_active(piolet_session, wa)
    assert cancelled.status == "cancelled"
    assert quotes.get_active_quote(piolet_session, wa) is None


def test_multi_line_quote_uses_bullets(piolet_session):
    wa = "+212600000005"
    lines = [_line("STD", 7, "m2"), _line("HYD", 5, "pieces")]
    quote = quotes.create_quote(piolet_session, wa, lines)
    rendered = quotes.render(piolet_session, quote)
    assert rendered.startswith("Devis 1 •\n• ")
    assert "\n• " in rendered
    assert rendered.endswith("répondre « Annuler ».")

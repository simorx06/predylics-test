"""Exact French message templates for the PIOLET flow.

Money is already formatted with its unit by ``format_money`` (e.g. "9,20 €"),
so the templates must never append another "€".
"""

from __future__ import annotations

from collections.abc import Sequence

from app.piolet.catalog import Product
from app.piolet.pricing import QuoteLine, format_area, format_money


def catalogue_list(products: Sequence[Product]) -> str:
    """Human list of products, e.g. 'Plaque standard (STD), ... et ... (MINI)'."""
    names = [f"{product.name} ({product.ref})" for product in products]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " et " + names[-1]


def render_line(line: QuoteLine) -> str:
    """One quote line, with the m² detail when the request was in m²."""
    price = format_money(line.unit_price_cents)
    if line.requested_m2 is not None and line.covered_m2 is not None:
        return (
            f"{line.name} ({line.ref}), {line.pieces} pièces à {price} chacune "
            f"({format_area(line.requested_m2)} m² demandés → "
            f"{format_area(line.covered_m2)} m² couverts)."
        )
    return f"{line.name} ({line.ref}), {line.pieces} pièces à {price} chacune."


def render_quote(
    number: int, lines: Sequence[QuoteLine], total_cents: int, replaces: int | None
) -> str:
    """Render a quote.

    One line keeps the SPEC format exactly. Several lines are listed one per
    line, each starting with "• ", between the header and the footer.
    """
    header = f"Devis {number} •"
    if replaces is not None:
        header += f" Remplace le devis {replaces}."
    footer = (
        f"Total à payer {format_money(total_cents)}. "
        f"Pour commander, écrivez ou dites « Je valide le devis {number} ». "
        "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
    )
    if len(lines) == 1:
        return f"{header} {render_line(lines[0])} {footer}"
    body = "\n".join(f"• {render_line(line)}" for line in lines)
    return f"{header}\n{body}\n{footer}"


def render_order_summary(lines: Sequence[QuoteLine], total_cents: int) -> str:
    """Summary used in the confirmation message."""
    body = " ".join(render_line(line) for line in lines)
    return f"{body} Total à payer {format_money(total_cents)}."


def ask_which_product(products: Sequence[Product]) -> str:
    return f"Quelle plaque souhaitez-vous ? {catalogue_list(products)} ?"


def ask_hydrofuge_format(products: Sequence[Product]) -> str:
    first, second = products[0], products[1]
    return f"Souhaitez-vous la {first.name} ({first.ref}) " f"ou la {second.name} ({second.ref}) ?"


def unknown_product(hint: str, products: Sequence[Product]) -> str:
    return (
        f"Je ne trouve pas « {hint} » dans le catalogue. "
        f"Voici ce que nous proposons : {catalogue_list(products)}."
    )


def ask_unit(quantity: float) -> str:
    return f"{format_area(quantity)} plaques ou {format_area(quantity)} m² ?"


def ask_quantity(name: str) -> str:
    return f"Combien de {name} souhaitez-vous ?"


def insufficient_stock(
    ref: str, available: int, alt_ref: str, alt_pieces: int, missing_m2: float
) -> str:
    return (
        f"Il ne reste que {available} {ref}. "
        f"Voulez-vous {available} {ref}, ou {available} {ref} + {alt_pieces} {alt_ref} "
        f"pour couvrir les {format_area(missing_m2)} m² manquants ?"
    )


def refuse_validation(number: int, active: int) -> str:
    return (
        f"Le devis {number} n'est plus valable. Le devis actif est le devis {active}. "
        f"Écrivez ou dites « Je valide le devis {active} »."
    )


def no_active_quote() -> str:
    return "Il n'y a aucun devis actif à valider."


def stock_insufficient_on_validation(ref: str, available: int) -> str:
    return (
        f"Le stock de {ref} a changé : il ne reste que {available}. "
        "Le devis n'a pas été validé. Modifiez la demande ou annulez."
    )


def stock_changed() -> str:
    return "Le stock a changé et n'est plus suffisant. Le devis n'a pas été validé."


def cancelled(number: int) -> str:
    return f"Le devis {number} est annulé. Aucune réservation n'a été faite."


def confirmed(reference: str, summary: str) -> str:
    return f"Votre commande est confirmée ! Référence {reference}. {summary}"


def already_confirmed(reference: str) -> str:
    return f"Votre commande est déjà confirmée ! Référence {reference}."


def understood(text: str) -> str:
    return f"J'ai compris : « {text} »"

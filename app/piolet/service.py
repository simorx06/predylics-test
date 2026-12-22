"""Tool-facing facade for the PIOLET flow.

These are the clean functions the phase 4 agent calls as tools. They take
structured input (what the LLM understood) and return a structured result plus
the exact French message to send. No LLM, no WhatsApp here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.models import Product, Quote
from app.piolet import orders, quotes, templates
from app.piolet.catalog import Catalog, load_catalog, match_product
from app.piolet.catalog import Product as CatalogProduct
from app.piolet.orders import ValidationResult, first_short_line
from app.piolet.pricing import QuoteLine, compute_line


@dataclass(frozen=True)
class ResolveResult:
    """Outcome of resolving the LLM's items into quote lines."""

    status: str  # ok | needs_clarification | unknown_product | needs_unit
    lines: list[QuoteLine] = field(default_factory=list)
    message: str | None = None


@dataclass(frozen=True)
class QuoteResult:
    """Outcome of building a quote."""

    status: str  # quoted | insufficient_stock
    quote: Quote | None
    message: str


@dataclass(frozen=True)
class CancelResult:
    """Outcome of cancelling the active quote."""

    status: str  # cancelled | nothing_to_cancel
    message: str


def _is_hydrofuge_pair(candidates: tuple[CatalogProduct, ...]) -> bool:
    return {product.ref for product in candidates} == {"HYD", "MINI"}


def resolve_request(items: list[dict], catalog: Catalog | None = None) -> ResolveResult:
    """Map product hints to refs and compute lines; ask when something is missing.

    ``items`` is the LLM's structured output: a list of
    ``{product_hint, quantity, unit}`` with ``unit`` in ``m2``, ``pieces`` or
    ``None``. Returns the first clarification needed, or the computed lines.
    """
    catalog = catalog or load_catalog()
    lines: list[QuoteLine] = []
    for item in items:
        hint = str(item.get("product_hint", "") or "")
        quantity = item.get("quantity")
        unit = item.get("unit")

        match = match_product(hint, catalog)
        if match.status == "unknown":
            return ResolveResult(
                "unknown_product", message=templates.unknown_product(hint, catalog.products)
            )
        if match.status == "ambiguous":
            if _is_hydrofuge_pair(match.candidates):
                return ResolveResult(
                    "needs_clarification",
                    message=templates.ask_hydrofuge_format(match.candidates),
                )
            return ResolveResult(
                "needs_clarification", message=templates.ask_which_product(match.candidates)
            )

        product = match.product
        if product is None:  # defensive: "matched" always carries a product
            return ResolveResult(
                "unknown_product", message=templates.unknown_product(hint, catalog.products)
            )
        if quantity is None:
            return ResolveResult(
                "needs_clarification", message=templates.ask_quantity(product.name)
            )
        if unit is None:
            return ResolveResult("needs_unit", message=templates.ask_unit(float(quantity)))
        lines.append(compute_line(product, float(quantity), unit))
    return ResolveResult("ok", lines=lines)


def _pick_alternative(catalog: Catalog, ref: str) -> CatalogProduct:
    """Pick the finest-grained other product to cover a missing area."""
    others = [product for product in catalog.products if product.ref != ref]
    if not others:
        return catalog.by_ref[ref]
    return min(others, key=lambda product: product.surface_m2)


def _insufficient_message(session: Session, catalog: Catalog, line: QuoteLine) -> str:
    product = session.get(Product, line.ref)
    available = product.stock if product is not None else 0
    alternative = _pick_alternative(catalog, line.ref)
    missing_m2 = max(0.0, (line.pieces - available) * line.surface_m2)
    alt_pieces = math.ceil(missing_m2 / alternative.surface_m2) if missing_m2 > 0 else 0
    return templates.insufficient_stock(
        line.ref, available, alternative.ref, alt_pieces, missing_m2
    )


def build_quote(
    session: Session,
    wa_id: str,
    lines: list[QuoteLine],
    mode: str = "replace",
    catalog: Catalog | None = None,
) -> QuoteResult:
    """Compute, check stock, supersede the active quote and save a new one.

    ``mode == "add"`` merges the new lines into the active quote (the same ref
    adds to its quantity); ``mode == "replace"`` starts a fresh request.
    """
    catalog = catalog or load_catalog()

    if mode == "add":
        active = quotes.get_active_quote(session, wa_id)
        if active is not None:
            lines = quotes.merge_lines(quotes.lines_from_quote(active), lines)

    short = first_short_line(session, lines)
    if short is not None:
        return QuoteResult(
            "insufficient_stock", None, _insufficient_message(session, catalog, short)
        )

    quote = quotes.create_quote(session, wa_id, lines)
    return QuoteResult("quoted", quote, quotes.render(session, quote))


def validate_quote(
    session: Session, wa_id: str, quote_number: int | None = None
) -> ValidationResult:
    """Validate a quote (the active one, or the named one)."""
    return orders.validate_quote(session, wa_id, quote_number)


def cancel_quote(session: Session, wa_id: str) -> CancelResult:
    """Cancel the active quote; nothing is reserved."""
    quote = quotes.cancel_active(session, wa_id)
    if quote is None:
        return CancelResult("nothing_to_cancel", templates.no_active_quote())
    return CancelResult("cancelled", templates.cancelled(quote.number))


def get_active_quote(session: Session, wa_id: str) -> Quote | None:
    """Return the active quote (context for the LLM)."""
    return quotes.get_active_quote(session, wa_id)

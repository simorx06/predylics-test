"""Quantity rules and French formatting. Plain Python, no LLM.

- Request in m²: boards = ceil(area / board surface); the covered area is shown.
- Request in pieces: the number is used as given.
- A number with no unit is not computed here: the caller must ask for the unit.
- No waste margin is added.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.piolet.catalog import Product


@dataclass(frozen=True)
class QuoteLine:
    """One line of a quote, with everything needed to render and reserve it."""

    ref: str
    name: str
    pieces: int
    unit_price_cents: int
    surface_m2: float
    requested_m2: float | None = None
    covered_m2: float | None = None

    @property
    def total_cents(self) -> int:
        return self.pieces * self.unit_price_cents


def format_money(cents: int) -> str:
    """Format cents as French money, e.g. 2760 -> '27,60 €' (unit included)."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100},{cents % 100:02d} €"


def format_area(m2: float) -> str:
    """Format an area in m², trimming trailing zeros, e.g. 7.5 -> '7,5'."""
    if float(m2).is_integer():
        return str(int(m2))
    return f"{m2:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def compute_line(product: Product, quantity: float, unit: str | None) -> QuoteLine:
    """Compute a quote line from a product, a quantity and a unit.

    ``unit == "m2"`` converts the area to boards and records the covered area.
    ``unit == "pieces"`` uses the number as given. ``unit is None`` raises
    ``ValueError`` so the caller asks the user for the unit.
    """
    if unit == "m2":
        pieces = math.ceil(quantity / product.surface_m2)
        return QuoteLine(
            ref=product.ref,
            name=product.name,
            pieces=pieces,
            unit_price_cents=product.price_cents,
            surface_m2=product.surface_m2,
            requested_m2=quantity,
            covered_m2=pieces * product.surface_m2,
        )
    if unit == "pieces":
        return QuoteLine(
            ref=product.ref,
            name=product.name,
            pieces=int(quantity),
            unit_price_cents=product.price_cents,
            surface_m2=product.surface_m2,
        )
    raise ValueError("unit is required (m2 or pieces)")

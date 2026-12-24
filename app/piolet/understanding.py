"""Structured output the LLM returns: understanding only, never computation.

The LLM maps a free-text message (French, Darija in Arabic script or Latin
letters, mixed with French product words) to an intent, a list of items and an
optional quote number. It never returns prices, board counts or quote text: the
phase 3 service computes all of that in plain Python.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal[
    "new_request",
    "modify_replace",
    "modify_add",
    "validate",
    "cancel",
    "question",
    "other",
]

Unit = Literal["m2", "pieces"]


class Item(BaseModel):
    """One product the customer asked for, kept in their own words."""

    product_hint: str = Field(
        description=(
            "The product exactly as the customer said it, in their own words. "
            "Never translated and never mapped to a catalogue ref (STD/HYD/MINI); "
            "the code does the matching."
        )
    )
    quantity: float | None = Field(
        default=None,
        description="The number the customer gave, or null when none was given.",
    )
    unit: Unit | None = Field(
        default=None,
        description=(
            "'m2' for square metres, 'pieces' for a count of boards, or null when "
            "the customer gave no unit (the code will then ask 'plaques ou m²')."
        ),
    )


class Understanding(BaseModel):
    """The LLM's structured understanding of one message."""

    intent: Intent = Field(description="What the customer wants to do.")
    items: list[Item] = Field(
        default_factory=list,
        description="Products mentioned, in the customer's own words. Empty when none.",
    )
    quote_number: int | None = Field(
        default=None,
        description=(
            "The quote number for a validate intent, or null when the customer did "
            "not name one (then it means the active quote)."
        ),
    )

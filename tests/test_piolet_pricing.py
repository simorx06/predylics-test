"""Quantity rules and French formatting."""

from __future__ import annotations

import pytest

from app.piolet.catalog import load_catalog
from app.piolet.pricing import compute_line, format_area, format_money


def _product(ref):
    return load_catalog(force=True).by_ref[ref]


def test_seven_m2_std_is_three_boards():
    line = compute_line(_product("STD"), 7, "m2")
    assert line.pieces == 3
    assert line.total_cents == 2760
    assert line.covered_m2 == 9


def test_seven_m2_mini_is_five_boards():
    line = compute_line(_product("MINI"), 7, "m2")
    assert line.pieces == 5
    assert line.total_cents == 4450
    assert line.covered_m2 == 7.5


def test_five_pieces_hyd_is_74_euros():
    line = compute_line(_product("HYD"), 5, "pieces")
    assert line.pieces == 5
    assert line.total_cents == 7400
    assert line.covered_m2 is None


def test_missing_unit_raises():
    with pytest.raises(ValueError):
        compute_line(_product("STD"), 7, None)


@pytest.mark.parametrize(
    ("cents", "expected"),
    [(920, "9,20 €"), (2760, "27,60 €"), (7400, "74,00 €"), (0, "0,00 €")],
)
def test_format_money(cents, expected):
    assert format_money(cents) == expected


@pytest.mark.parametrize(
    ("m2", "expected"),
    [(7, "7"), (9, "9"), (7.5, "7,5"), (1.5, "1,5")],
)
def test_format_area(m2, expected):
    assert format_area(m2) == expected

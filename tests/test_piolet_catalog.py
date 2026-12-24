"""Catalogue loading and token matching."""

from __future__ import annotations

import pytest
import yaml

from app.piolet.catalog import CatalogError, load_catalog, match_product


def test_loads_three_products():
    catalog = load_catalog(force=True)
    assert {product.ref for product in catalog.products} == {"STD", "HYD", "MINI"}
    std = catalog.by_ref["STD"]
    assert std.name == "Plaque standard"
    assert std.surface_m2 == 3
    assert std.price_cents == 920
    assert std.stock == 40


@pytest.mark.parametrize(
    ("hint", "expected"),
    [
        ("plaques standard", "STD"),
        ("plaques hydrofuges grand format", "HYD"),
        ("hydrofuges compactes", "MINI"),
        ("standard", "STD"),
        ("compacte", "MINI"),
        ("STD", "STD"),
        ("hydrofuge grand format", "HYD"),
        ("placate standard", "STD"),
        ("placa hydrofuge grand format", "HYD"),
    ],
)
def test_matches_specific_products(hint, expected):
    catalog = load_catalog(force=True)
    match = match_product(hint, catalog)
    assert match.status == "matched"
    assert match.product.ref == expected


def test_hydrofuge_alone_is_ambiguous():
    catalog = load_catalog(force=True)
    match = match_product("hydrofuge", catalog)
    assert match.status == "ambiguous"
    assert {product.ref for product in match.candidates} == {"HYD", "MINI"}


def test_des_plaques_is_ambiguous_all():
    catalog = load_catalog(force=True)
    match = match_product("des plaques", catalog)
    assert match.status == "ambiguous"
    assert {product.ref for product in match.candidates} == {"STD", "HYD", "MINI"}


def test_bghit_placate_is_ambiguous_all():
    catalog = load_catalog(force=True)
    match = match_product("bghit placate", catalog)
    assert match.status == "ambiguous"
    assert {product.ref for product in match.candidates} == {"STD", "HYD", "MINI"}


@pytest.mark.parametrize("hint", ["ciment", "minimum", "bonjour"])
def test_unknown_products(hint):
    catalog = load_catalog(force=True)
    assert match_product(hint, catalog).status == "unknown"


def test_duplicate_ref_is_rejected(piolet_config_dir):
    path = piolet_config_dir / "piolet_catalog.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["products"].append(dict(data["products"][0]))
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(force=True)

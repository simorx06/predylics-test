"""PIOLET catalogue: products loaded from ``config/piolet_catalog.yaml``.

The file is reloaded at most every 60 seconds so an edit applies without a
restart. Matching is token-based: a product matches when all tokens of one of
its keywords (ref, name or synonym) appear in the hint's tokens. Refs match only
as a whole token, never as a substring. When several products match, the one
with the most specific (longest) matching keyword wins; a tie is ambiguous.
Generic terms (plaque, placo) only count when no specific product matched.
"""

from __future__ import annotations

import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.config import get_settings

CATALOG_TTL_SECONDS = 60.0


class CatalogError(Exception):
    """Raised when ``config/piolet_catalog.yaml`` is invalid."""


@dataclass(frozen=True)
class Product:
    """One catalogue product."""

    ref: str
    name: str
    surface_m2: float
    price_cents: int
    stock: int
    synonyms: tuple[str, ...] = ()


@dataclass(frozen=True)
class Catalog:
    """Validated catalogue."""

    products: tuple[Product, ...]
    generic_terms: tuple[str, ...] = ()
    by_ref: dict[str, Product] = field(default_factory=dict)


@dataclass(frozen=True)
class ProductMatch:
    """Result of matching a free-text hint to a product."""

    status: str  # "matched" | "ambiguous" | "unknown"
    product: Product | None = None
    candidates: tuple[Product, ...] = ()


def normalise(text: str) -> str:
    """Lowercase, strip accents and collapse spaces."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.lower().split())


def _singularise(word: str) -> str:
    """Drop a trailing s or x (naive French/English singularisation)."""
    if len(word) > 1 and word[-1] in "sx":
        return word[:-1]
    return word


def tokenise(text: str) -> list[str]:
    """Normalise then singularise each word."""
    return [_singularise(word) for word in normalise(text).split()]


def _keywords(product: Product) -> list[str]:
    return [product.ref, product.name, *product.synonyms]


def _specificity(keyword: str, hint_tokens: set[str]) -> int | None:
    """Return a score if all keyword tokens are in the hint, else None.

    The score favours keywords with more tokens, then longer keywords, so a
    specific phrase ("hydrofuge compacte") beats a generic one ("hydrofuge").
    """
    keyword_tokens = tokenise(keyword)
    if not keyword_tokens:
        return None
    if all(token in hint_tokens for token in keyword_tokens):
        return len(keyword_tokens) * 1000 + len(keyword)
    return None


def match_product(hint: str, catalog: Catalog) -> ProductMatch:
    """Match a free-text hint to a product using token matching."""
    hint_tokens = set(tokenise(hint))
    if not hint_tokens:
        return ProductMatch("unknown")

    best: dict[str, int] = {}
    for product in catalog.products:
        score: int | None = None
        for keyword in _keywords(product):
            candidate = _specificity(keyword, hint_tokens)
            if candidate is not None and (score is None or candidate > score):
                score = candidate
        if score is not None:
            best[product.ref] = score

    if best:
        top = max(best.values())
        winners = [ref for ref, score in best.items() if score == top]
        if len(winners) == 1:
            return ProductMatch("matched", product=catalog.by_ref[winners[0]])
        return ProductMatch("ambiguous", candidates=tuple(catalog.by_ref[ref] for ref in winners))

    # No specific product matched: fall back to generic terms.
    for term in catalog.generic_terms:
        term_tokens = tokenise(term)
        if term_tokens and all(token in hint_tokens for token in term_tokens):
            return ProductMatch("ambiguous", candidates=catalog.products)

    return ProductMatch("unknown")


_cache: Catalog | None = None
_cached_at: float = 0.0


def reset_catalog_cache() -> None:
    """Clear the catalogue cache (used by tests and on config changes)."""
    global _cache, _cached_at
    _cache = None
    _cached_at = 0.0


def _load_raw() -> dict:
    settings = get_settings()
    path = Path(settings.config_dir) / "piolet_catalog.yaml"
    if not path.is_file():
        raise CatalogError(f"missing catalogue: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise CatalogError(f"catalogue must be a mapping: {path}")
    return data


def _build(data: dict) -> Catalog:
    products: list[Product] = []
    seen_refs: set[str] = set()
    for entry in data.get("products", []) or []:
        ref = str(entry.get("ref", "")).strip()
        name = str(entry.get("name", "")).strip()
        if not ref or not name:
            raise CatalogError(f"incomplete product entry: {entry!r}")
        if ref in seen_refs:
            raise CatalogError(f"duplicate product ref: {ref}")
        try:
            surface_m2 = float(entry["surface_m2"])
            price_cents = int(entry["price_cents"])
            stock = int(entry["stock"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CatalogError(f"invalid product numbers for {ref}: {entry!r}") from exc
        if surface_m2 <= 0 or price_cents < 0 or stock < 0:
            raise CatalogError(f"invalid product values for {ref}: {entry!r}")

        synonyms = tuple(
            str(synonym).strip()
            for synonym in (entry.get("synonyms") or [])
            if str(synonym).strip()
        )
        seen_refs.add(ref)
        products.append(Product(ref, name, surface_m2, price_cents, stock, synonyms))

    if not products:
        raise CatalogError("catalogue has no products")

    generic_terms = tuple(
        str(term).strip() for term in (data.get("generic_terms") or []) if str(term).strip()
    )
    by_ref = {product.ref: product for product in products}
    return Catalog(tuple(products), generic_terms, by_ref)


def load_catalog(force: bool = False) -> Catalog:
    """Return the validated catalogue, cached for 60 seconds."""
    global _cache, _cached_at

    now = time.monotonic()
    if not force and _cache is not None and (now - _cached_at) < CATALOG_TTL_SECONDS:
        return _cache

    catalog = _build(_load_raw())
    _cache = catalog
    _cached_at = now
    return catalog


def load_catalog_safe() -> Catalog:
    """Reload the catalogue, falling back to the last good copy on a bad edit."""
    try:
        return load_catalog()
    except CatalogError:
        if _cache is not None:
            return _cache
        raise

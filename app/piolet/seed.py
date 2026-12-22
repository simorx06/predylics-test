"""Seed the products table from the catalogue YAML.

Definitions (name, surface, price) are refreshed on every start; stock is only
inserted for new refs so reservations survive a restart. Use
``python -m app.piolet.reset_stock`` to reset stock from the YAML for a demo.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.models import Product
from app.piolet.catalog import Catalog
from app.piolet.catalog import Product as CatalogProduct


def _new_product(product: CatalogProduct) -> Product:
    return Product(
        ref=product.ref,
        name=product.name,
        surface_m2=product.surface_m2,
        price_cents=product.price_cents,
        stock=product.stock,
    )


def seed_products(session: Session, catalog: Catalog) -> None:
    """Insert missing products and refresh definitions; keep existing stock."""
    for product in catalog.products:
        row = session.get(Product, product.ref)
        if row is None:
            session.add(_new_product(product))
        else:
            row.name = product.name
            row.surface_m2 = product.surface_m2
            row.price_cents = product.price_cents
    session.commit()


def reset_stock(session: Session, catalog: Catalog) -> None:
    """Set every product's stock back to the catalogue value."""
    for product in catalog.products:
        row = session.get(Product, product.ref)
        if row is None:
            session.add(_new_product(product))
        else:
            row.stock = product.stock
    session.commit()

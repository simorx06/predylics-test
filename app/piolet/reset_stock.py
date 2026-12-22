"""Reset the products stock from config/piolet_catalog.yaml (for demos).

Usage: python -m app.piolet.reset_stock
"""

from __future__ import annotations

from app.core.db import Base, get_engine, get_sessionmaker
from app.core.logging import configure_logging
from app.piolet.catalog import load_catalog
from app.piolet.seed import reset_stock


def main() -> None:
    configure_logging("INFO")
    Base.metadata.create_all(get_engine())
    catalog = load_catalog(force=True)
    session = get_sessionmaker()()
    try:
        reset_stock(session, catalog)
    finally:
        session.close()
    print(f"Stock reset from the catalogue ({len(catalog.products)} products).")


if __name__ == "__main__":
    main()

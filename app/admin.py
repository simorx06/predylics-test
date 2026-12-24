"""Demo reset: restore stock and clear the demo tables.

Used before a demo so the journeys start from a clean state. The endpoint that
calls this is protected by a bearer token (``ADMIN_TOKEN``); see ``app.main``.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.models import Dispatch, Message, Order, Quote, ReceivedResult
from app.piolet.catalog import load_catalog
from app.piolet.seed import reset_stock


def reset_demo_data(session: Session) -> dict[str, int]:
    """Reset stock from the catalogue and delete the demo rows.

    Resets the products stock from ``config/piolet_catalog.yaml`` and deletes
    quotes, orders, messages, dispatches and received_results. Orders are
    deleted before quotes because they reference them. Returns the number of
    rows deleted per table.
    """
    catalog = load_catalog(force=True)
    reset_stock(session, catalog)

    deleted = {
        "orders": session.query(Order).delete(),
        "quotes": session.query(Quote).delete(),
        "messages": session.query(Message).delete(),
        "dispatches": session.query(Dispatch).delete(),
        "received_results": session.query(ReceivedResult).delete(),
    }
    session.commit()
    return deleted

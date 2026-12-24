"""POST /admin/demo-reset: bearer-token protection and the reset itself."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.models import Dispatch, Message, Order, Product, Quote, ReceivedResult
from tests.conftest import TEST_ADMIN_TOKEN


def test_demo_reset_requires_token(client: TestClient) -> None:
    response = client.post("/admin/demo-reset")
    assert response.status_code == 401


def test_demo_reset_rejects_wrong_token(client: TestClient) -> None:
    response = client.post(
        "/admin/demo-reset",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert response.status_code == 401


def test_demo_reset_disabled_when_token_empty(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_token", "")
    response = client.post(
        "/admin/demo-reset",
        headers={"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"},
    )
    assert response.status_code == 401


def test_demo_reset_clears_tables_and_restores_stock(
    client: TestClient, piolet_session: Session, piolet_catalog
) -> None:
    session = piolet_session
    expected_stock = piolet_catalog.by_ref["STD"].stock

    # Dirty the stock and add one row in every demo table.
    session.get(Product, "STD").stock = 1
    session.add(
        Quote(
            wa_id="+212600000001",
            number=1,
            status="active",
            lines_json="[]",
            total_cents=0,
        )
    )
    session.commit()
    quote = session.query(Quote).one()
    session.add(
        Order(
            reference="CMD-TEST-1",
            quote_id=quote.id,
            wa_id="+212600000001",
            status="confirmed",
        )
    )
    session.add(Message(wa_id="+212600000001", direction="in", type="text", text="bonjour"))
    session.add(Dispatch(patient_id="P01", prescription_sha256="a" * 64, status="sent"))
    session.add(
        ReceivedResult(
            patient_id="P01",
            wa_message_id="wamid.TEST",
            sha256="b" * 64,
            path="/tmp/result.pdf",
        )
    )
    session.commit()

    response = client.post(
        "/admin/demo-reset",
        headers={"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

    session.expire_all()
    assert session.get(Product, "STD").stock == expected_stock
    assert session.query(Quote).count() == 0
    assert session.query(Order).count() == 0
    assert session.query(Message).count() == 0
    assert session.query(Dispatch).count() == 0
    assert session.query(ReceivedResult).count() == 0

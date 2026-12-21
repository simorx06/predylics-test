"""Shared test setup.

Environment variables must be set before importing the app so that Settings and
the database engine pick up the test values.
"""

from __future__ import annotations

import hashlib
import hmac
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_predylics.db")
os.environ.setdefault("WHATSAPP_APP_SECRET", "test-app-secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "test-verify-token")
os.environ.setdefault("WHATSAPP_ACCESS_TOKEN", "test-access-token")
os.environ.setdefault("WHATSAPP_GRAPH_VERSION", "v21.0")
os.environ.setdefault("CONFIG_DIR", "config")

from collections.abc import Callable  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import Base, get_engine, get_sessionmaker, reset_engine  # noqa: E402
from app.core.models import ProcessedMessage  # noqa: E402
from app.main import app  # noqa: E402
from app.whatsapp.client import WhatsAppClient  # noqa: E402

TEST_SECRET = os.environ["WHATSAPP_APP_SECRET"]
TEST_VERIFY_TOKEN = os.environ["WHATSAPP_VERIFY_TOKEN"]


def build_text_payload(
    text: str,
    wa_id: str = "+212600000001",
    message_id: str = "wamid.TEST1",
    phone_number_id: str = "1529869786878140",
) -> dict:
    """Build a WhatsApp webhook payload carrying a single text message."""
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15556329659",
                                "phone_number_id": phone_number_id,
                            },
                            "messages": [
                                {
                                    "from": wa_id,
                                    "id": message_id,
                                    "timestamp": "1700000000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def build_signature_header(body: bytes, secret: str = TEST_SECRET) -> dict[str, str]:
    """Build the X-Hub-Signature-256 header for a raw request body."""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return {
        "X-Hub-Signature-256": f"sha256={digest}",
        "Content-Type": "application/json",
    }


@pytest.fixture(scope="session", autouse=True)
def _prepare_database():
    reset_engine()
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    yield
    Base.metadata.drop_all(get_engine())


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    session = get_sessionmaker()()
    try:
        session.query(ProcessedMessage).delete()
        session.commit()
    finally:
        session.close()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def text_payload() -> Callable[..., dict]:
    return build_text_payload


@pytest.fixture
def sig_header() -> Callable[..., dict[str, str]]:
    return build_signature_header


@pytest.fixture
def fake_whatsapp(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Capture outbound text messages instead of calling the Meta API."""
    sent: list[dict[str, str]] = []

    def fake_send_text(self: WhatsAppClient, phone_number_id: str, to: str, body: str) -> dict:
        sent.append({"phone_number_id": phone_number_id, "to": to, "body": body})
        return {"messages": [{"id": "wamid.RESPONSE"}]}

    monkeypatch.setattr(WhatsAppClient, "send_text", fake_send_text)
    return sent

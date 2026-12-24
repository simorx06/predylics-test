"""Shared test setup.

Environment variables must be set before importing the app so that Settings and
the database engine pick up the test values.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import tempfile

_RECEIVED_DIR = tempfile.mkdtemp(prefix="predylics-received-")

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_predylics.db")
os.environ.setdefault("WHATSAPP_APP_SECRET", "test-app-secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "test-verify-token")
os.environ.setdefault("WHATSAPP_ACCESS_TOKEN", "test-access-token")
os.environ.setdefault("WHATSAPP_GRAPH_VERSION", "v21.0")
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token")
os.environ.setdefault("CONFIG_DIR", "config")
os.environ.setdefault("RECEIVED_DIR", _RECEIVED_DIR)
# Tests always use the committed placeholder numbers, never config/doctor.local.yaml.
os.environ.setdefault("DOCTOR_CONFIG_PATH", "config/doctor.yaml")

from collections.abc import Callable  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.db import Base, get_engine, get_sessionmaker, reset_engine  # noqa: E402
from app.core.models import (  # noqa: E402
    Dispatch,
    Message,
    Order,
    ProcessedMessage,
    Product,
    Quote,
    ReceivedResult,
)
from app.doctor.config import reset_doctor_config_cache  # noqa: E402
from app.main import app  # noqa: E402
from app.piolet.catalog import load_catalog, reset_catalog_cache  # noqa: E402
from app.piolet.seed import seed_products  # noqa: E402
from app.whatsapp.client import WhatsAppClient  # noqa: E402

TEST_SECRET = os.environ["WHATSAPP_APP_SECRET"]
TEST_VERIFY_TOKEN = os.environ["WHATSAPP_VERIFY_TOKEN"]
TEST_ADMIN_TOKEN = os.environ["ADMIN_TOKEN"]
DOCTOR_FILES_DIR = Path("data/doctor")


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


def build_document_payload(
    media_id: str = "MEDIA-P01",
    filename: str = "bilan-P01.pdf",
    mime_type: str = "application/pdf",
    wa_id: str = "+212600000001",
    message_id: str = "wamid.DOC1",
    phone_number_id: str = "1529869786878140",
) -> dict:
    """Build a WhatsApp webhook payload carrying a single document message."""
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
                                    "type": "document",
                                    "document": {
                                        "id": media_id,
                                        "filename": filename,
                                        "mime_type": mime_type,
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def build_audio_payload(
    media_id: str = "MEDIA-AUDIO",
    mime_type: str = "audio/ogg; codecs=opus",
    wa_id: str = "+212600000001",
    message_id: str = "wamid.AUDIO1",
    phone_number_id: str = "1529869786878140",
) -> dict:
    """Build a WhatsApp webhook payload carrying a single voice note."""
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
                                    "type": "audio",
                                    "audio": {
                                        "id": media_id,
                                        "mime_type": mime_type,
                                        "voice": True,
                                        "sha256": "0" * 64,
                                    },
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
    shutil.rmtree(_RECEIVED_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    session = get_sessionmaker()()
    try:
        session.query(Order).delete()
        session.query(Quote).delete()
        session.query(Message).delete()
        session.query(Product).delete()
        session.query(Dispatch).delete()
        session.query(ReceivedResult).delete()
        session.query(ProcessedMessage).delete()
        session.commit()
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _reset_doctor_config():
    reset_doctor_config_cache()
    yield
    reset_doctor_config_cache()


@pytest.fixture(autouse=True)
def _reset_piolet_catalog():
    reset_catalog_cache()
    yield
    reset_catalog_cache()


@pytest.fixture
def piolet_catalog():
    """The validated catalogue, freshly loaded."""
    return load_catalog(force=True)


@pytest.fixture
def piolet_session(piolet_catalog):
    """A session with the products table seeded from the catalogue."""
    session = get_sessionmaker()()
    seed_products(session, piolet_catalog)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def piolet_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Copy piolet_catalog.yaml to a temp dir and point settings at it."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    shutil.copy(Path("config/piolet_catalog.yaml"), config_dir / "piolet_catalog.yaml")
    settings = get_settings()
    monkeypatch.setattr(settings, "config_dir", str(config_dir))
    reset_catalog_cache()
    yield config_dir
    reset_catalog_cache()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def piolet_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force the piolet flow regardless of the current channels.yaml value."""
    monkeypatch.setattr("app.main.get_flow_for_phone_number_id", lambda _: "piolet")


@pytest.fixture
def text_payload() -> Callable[..., dict]:
    return build_text_payload


@pytest.fixture
def document_payload() -> Callable[..., dict]:
    return build_document_payload


@pytest.fixture
def audio_payload() -> Callable[..., dict]:
    return build_audio_payload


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


class FakeLLM:
    """Scripted stand-in for the understanding step (no OpenAI call).

    Push ``Understanding`` objects (or exceptions) onto ``queue``; each call pops
    the next one. ``calls`` records the arguments of every call so tests can
    assert the context (history and active quote) that was passed.
    """

    def __init__(self) -> None:
        self.queue: list[object] = []
        self.calls: list[dict] = []

    def push(self, *items: object) -> FakeLLM:
        self.queue.extend(items)
        return self

    def __call__(self, text, history=None, active_quote=None):
        self.calls.append(
            {
                "text": text,
                "history": list(history or []),
                "active_quote": active_quote,
            }
        )
        if not self.queue:
            raise AssertionError(f"fake_llm has no scripted response for {text!r}")
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    """Replace the LLM understanding step with a scripted queue."""
    from app.piolet import llm

    fake = FakeLLM()
    monkeypatch.setattr(llm, "understand", fake)
    return fake


@pytest.fixture
def fake_whatsapp_media(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Capture document sends and serve media downloads from a dict."""
    state: dict = {"sent": [], "downloads": {}, "fail_send": False}

    def fake_download_media(self: WhatsAppClient, media_id: str) -> bytes:
        return state["downloads"][media_id]

    def fake_send_document(
        self: WhatsAppClient,
        phone_number_id: str,
        to: str,
        pdf_bytes: bytes,
        filename: str,
        caption: str = "",
    ) -> dict:
        if state["fail_send"]:
            raise RuntimeError("131030 recipient not in allowed list")
        state["sent"].append(
            {
                "phone_number_id": phone_number_id,
                "to": to,
                "pdf_bytes": pdf_bytes,
                "filename": filename,
                "caption": caption,
            }
        )
        return {"messages": [{"id": f"wamid.DOC{len(state['sent'])}"}]}

    monkeypatch.setattr(WhatsAppClient, "download_media", fake_download_media)
    monkeypatch.setattr(WhatsAppClient, "send_document", fake_send_document)
    return state


@pytest.fixture
def fake_media_download(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Serve media downloads from a dict; ``fail`` forces a download error."""
    state: dict = {"downloads": {}, "fail": False}

    def fake_download_media(self: WhatsAppClient, media_id: str) -> bytes:
        if state["fail"]:
            raise RuntimeError("media download failed")
        return state["downloads"][media_id]

    monkeypatch.setattr(WhatsAppClient, "download_media", fake_download_media)
    return state


class FakeTranscription:
    """Scripted stand-in for the transcription step (no OpenAI call).

    Push strings (or exceptions) onto ``queue``; each call pops the next one.
    ``calls`` records the arguments of every call so tests can assert what was
    passed (the audio bytes and the mime type).
    """

    def __init__(self) -> None:
        self.queue: list[object] = []
        self.calls: list[dict] = []

    def push(self, *items: object) -> FakeTranscription:
        self.queue.extend(items)
        return self

    def __call__(self, audio_bytes, mime_type=None):
        self.calls.append({"audio_bytes": audio_bytes, "mime_type": mime_type})
        if not self.queue:
            raise AssertionError("fake_transcription has no scripted response")
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_transcription(monkeypatch: pytest.MonkeyPatch) -> FakeTranscription:
    """Replace the transcription step with a scripted queue."""
    from app.piolet import transcription

    fake = FakeTranscription()
    monkeypatch.setattr(transcription, "transcribe", fake)
    return fake


@pytest.fixture
def doctor_pdf_bytes() -> Callable[[str], bytes]:
    """Read one of the real PDFs from data/doctor."""

    def _read(name: str) -> bytes:
        return (DOCTOR_FILES_DIR / name).read_bytes()

    return _read


@pytest.fixture
def doctor_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Copy doctor.yaml and the PDFs to a temp dir and point settings at it."""
    config_dir = tmp_path / "config"
    files_dir = tmp_path / "doctor"
    config_dir.mkdir()
    files_dir.mkdir()
    for pdf in DOCTOR_FILES_DIR.glob("*.pdf"):
        shutil.copy(pdf, files_dir / pdf.name)
    shutil.copy(Path("config/doctor.yaml"), config_dir / "doctor.yaml")

    settings = get_settings()
    monkeypatch.setattr(settings, "config_dir", str(config_dir))
    monkeypatch.setattr(settings, "doctor_files_dir", str(files_dir))
    monkeypatch.setattr(settings, "doctor_config_path", str(config_dir / "doctor.yaml"))
    reset_doctor_config_cache()
    yield config_dir, files_dir
    reset_doctor_config_cache()

"""Exercise 2 doctor relay: the acceptance cases."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
import yaml
from fastapi.testclient import TestClient

from app.core.db import get_sessionmaker
from app.core.models import Dispatch


@pytest.fixture(autouse=True)
def _doctor_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force the doctor flow regardless of the current channels.yaml value."""
    monkeypatch.setattr("app.main.get_flow_for_phone_number_id", lambda _: "doctor")


def _post(client: TestClient, payload: dict, sig_header: Callable[..., dict]) -> object:
    body = json.dumps(payload).encode("utf-8")
    return client.post("/webhook", content=body, headers=sig_header(body))


def _dispatch_status(patient_id: str) -> str | None:
    session = get_sessionmaker()()
    try:
        row = session.query(Dispatch).filter(Dispatch.patient_id == patient_id).first()
        return row.status if row else None
    finally:
        session.close()


def test_p01_receives_its_prescription(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")

    response = _post(
        client,
        document_payload(media_id="MEDIA-P01", message_id="wamid.D1"),
        sig_header,
    )

    assert response.status_code == 200
    assert len(fake_whatsapp_media["sent"]) == 1
    sent = fake_whatsapp_media["sent"][0]
    assert sent["to"] == "+212600000001"
    assert sent["filename"] == "ordonnance-P01.pdf"
    assert sent["caption"] == "Voici votre ordonnance."
    assert fake_whatsapp == []


def test_same_file_again_is_not_resent(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")

    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D1"), sig_header)
    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D2"), sig_header)

    assert len(fake_whatsapp_media["sent"]) == 1
    assert any("déjà été envoyée" in message["body"] for message in fake_whatsapp)


def test_mismatched_document_is_not_sent(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P02"] = doctor_pdf_bytes("bilan-P02.pdf")

    _post(
        client,
        document_payload(
            media_id="MEDIA-P02",
            filename="bilan-P02.pdf",
            message_id="wamid.D3",
        ),
        sig_header,
    )

    assert fake_whatsapp_media["sent"] == []
    assert any("ne correspond pas" in message["body"] for message in fake_whatsapp)


def test_unknown_number_gets_nothing(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-X"] = doctor_pdf_bytes("bilan-P01.pdf")

    _post(
        client,
        document_payload(
            media_id="MEDIA-X",
            wa_id="+212600000000",
            message_id="wamid.D4",
        ),
        sig_header,
    )

    assert fake_whatsapp_media["sent"] == []
    assert any("réservé aux patients" in message["body"] for message in fake_whatsapp)


def test_text_instead_of_pdf_gets_instructions(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    text_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
) -> None:
    _post(client, text_payload("bonjour", message_id="wamid.D5"), sig_header)

    assert fake_whatsapp_media["sent"] == []
    assert any("format PDF" in message["body"] for message in fake_whatsapp)


def test_unauthorized_patient_gets_not_available(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
    doctor_config_dir,
    monkeypatch,
) -> None:
    config_dir, _ = doctor_config_dir
    monkeypatch.setattr("app.doctor.config.DOCTOR_CONFIG_TTL_SECONDS", 0.0)

    data = yaml.safe_load((config_dir / "doctor.yaml").read_text(encoding="utf-8"))
    data["patients"][0]["authorized"] = False
    (config_dir / "doctor.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")

    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")
    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D6"), sig_header)

    assert fake_whatsapp_media["sent"] == []
    assert any("pas encore disponible" in message["body"] for message in fake_whatsapp)


def test_two_message_ids_same_file_send_once(
    client: TestClient,
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")

    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D7"), sig_header)
    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D8"), sig_header)

    assert len(fake_whatsapp_media["sent"]) == 1


def test_same_message_id_is_handled_once(
    client: TestClient,
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")

    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D9"), sig_header)
    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D9"), sig_header)

    assert len(fake_whatsapp_media["sent"]) == 1


def test_send_failure_is_logged_and_retryable(
    client: TestClient,
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
) -> None:
    fake_whatsapp_media["downloads"]["MEDIA-P01"] = doctor_pdf_bytes("bilan-P01.pdf")
    fake_whatsapp_media["fail_send"] = True

    response = _post(
        client,
        document_payload(media_id="MEDIA-P01", message_id="wamid.D10"),
        sig_header,
    )

    assert response.status_code == 200
    assert fake_whatsapp_media["sent"] == []
    assert _dispatch_status("P01") == "failed"

    fake_whatsapp_media["fail_send"] = False
    _post(client, document_payload(media_id="MEDIA-P01", message_id="wamid.D11"), sig_header)

    assert len(fake_whatsapp_media["sent"]) == 1
    assert _dispatch_status("P01") == "sent"


def test_config_edit_new_phone_is_picked_up(
    client: TestClient,
    fake_whatsapp_media: dict,
    document_payload: Callable[..., dict],
    sig_header: Callable[..., dict],
    doctor_pdf_bytes: Callable[[str], bytes],
    doctor_config_dir,
    monkeypatch,
) -> None:
    config_dir, _ = doctor_config_dir
    monkeypatch.setattr("app.doctor.config.DOCTOR_CONFIG_TTL_SECONDS", 0.0)

    data = yaml.safe_load((config_dir / "doctor.yaml").read_text(encoding="utf-8"))
    data["patients"][1]["phone"] = "+212600000002"
    (config_dir / "doctor.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")

    fake_whatsapp_media["downloads"]["MEDIA-P02"] = doctor_pdf_bytes("bilan-P02.pdf")
    _post(
        client,
        document_payload(
            media_id="MEDIA-P02",
            filename="bilan-P02.pdf",
            wa_id="+212600000002",
            message_id="wamid.D12",
        ),
        sig_header,
    )

    assert len(fake_whatsapp_media["sent"]) == 1
    assert fake_whatsapp_media["sent"][0]["filename"] == "ordonnance-P02.pdf"

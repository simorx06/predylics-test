"""Exercise 2 (doctor) flow: relay an approved prescription to the sender.

Rules only, no LLM: a medical, zero-error flow. The recipient is always the
sender; there is no code path that sends to another number. A failed WhatsApp
send is logged and the handler continues: it never crashes and never retries in
a loop.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.db import get_sessionmaker
from app.core.models import Dispatch, ReceivedResult
from app.doctor.config import (
    DoctorConfigError,
    Patient,
    load_doctor_config_safe,
    normalise_phone,
)
from app.doctor.pdf import extract_patient_ids
from app.doctor.storage import save_received_result, sha256_hex
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.webhook import IncomingMessage

logger = logging.getLogger(__name__)

UNKNOWN_NUMBER_REPLY = (
    "Bonjour, ce service est réservé aux patients du cabinet. "
    "Si vous pensez qu'il s'agit d'une erreur, contactez le cabinet."
)
NOT_A_PDF_REPLY = "Merci d'envoyer votre résultat d'analyse au format PDF."
DOWNLOAD_FAILED_REPLY = "Impossible de lire le document. Merci de réessayer."
MISMATCH_REPLY = (
    "Ce document ne correspond pas au numéro utilisé. Aucune ordonnance n'a été envoyée."
)
NOT_AVAILABLE_REPLY = "Résultat bien reçu. Votre ordonnance n'est pas encore disponible."
ALREADY_SENT_TEMPLATE = "Votre ordonnance vous a déjà été envoyée le {date}."
SENT_CAPTION = "Voici votre ordonnance."


def _reply(client: WhatsAppClient, message: IncomingMessage, body: str) -> None:
    """Send a text reply; a failed reply must never crash the handler."""
    try:
        client.send_text(message.phone_number_id, message.wa_id, body)
    except Exception:  # noqa: BLE001 - log and continue
        logger.exception("failed to send text reply to %s", message.wa_id)


def _format_date(value: datetime | None) -> str:
    if value is None:
        return "date inconnue"
    return value.astimezone(timezone.utc).strftime("%d/%m/%Y")  # noqa: UP017


def _is_pdf(message: IncomingMessage) -> bool:
    if message.type != "document" or not message.media_id:
        return False
    mime = (message.mime_type or "").lower()
    filename = (message.filename or "").lower()
    return mime == "application/pdf" or filename.endswith(".pdf")


def _find_patient(wa_id: str) -> Patient | None:
    try:
        config = load_doctor_config_safe()
    except DoctorConfigError:
        logger.exception("doctor config is invalid and no cached copy is available")
        return None
    return config.by_phone.get(normalise_phone(wa_id))


def _record_received(
    session: Session,
    patient_id: str,
    message: IncomingMessage,
    digest: str,
    path: Path,
) -> None:
    existing = (
        session.query(ReceivedResult)
        .filter(
            ReceivedResult.patient_id == patient_id,
            ReceivedResult.sha256 == digest,
        )
        .first()
    )
    if existing is not None:
        return

    session.add(
        ReceivedResult(
            patient_id=patient_id,
            wa_message_id=message.message_id,
            sha256=digest,
            path=str(path),
        )
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()


def _claim_dispatch(
    session: Session, patient_id: str, prescription_sha256: str
) -> tuple[str, Dispatch | None]:
    """Claim the right to send once.

    Returns ``(state, dispatch)`` where state is ``claimed``, ``sent``,
    ``pending`` or ``failed``. A ``failed`` row is reset to ``pending`` so a
    later message can retry.
    """
    existing = (
        session.query(Dispatch)
        .filter(
            Dispatch.patient_id == patient_id,
            Dispatch.prescription_sha256 == prescription_sha256,
        )
        .first()
    )
    if existing is not None:
        if existing.status == "sent":
            return "sent", existing
        if existing.status == "pending":
            return "pending", existing
        existing.status = "pending"
        existing.wa_message_id = None
        session.commit()
        return "claimed", existing

    dispatch = Dispatch(
        patient_id=patient_id,
        prescription_sha256=prescription_sha256,
        status="pending",
    )
    session.add(dispatch)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return "pending", None
    return "claimed", dispatch


def _mark_sent(session: Session, dispatch: Dispatch, wa_message_id: str | None) -> None:
    dispatch.status = "sent"
    dispatch.wa_message_id = wa_message_id
    dispatch.sent_at = datetime.now(timezone.utc)  # noqa: UP017
    session.commit()


def _mark_failed(session: Session, dispatch: Dispatch) -> None:
    dispatch.status = "failed"
    session.commit()


def handle_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Handle one inbound message for the doctor flow."""
    patient = _find_patient(message.wa_id)
    if patient is None:
        logger.warning("unknown sender %s; nothing sent", message.wa_id)
        _reply(client, message, UNKNOWN_NUMBER_REPLY)
        return

    if not _is_pdf(message):
        _reply(client, message, NOT_A_PDF_REPLY)
        return

    try:
        pdf_bytes = client.download_media(message.media_id)
    except Exception:  # noqa: BLE001 - log and continue
        logger.exception("failed to download media %s", message.media_id)
        _reply(client, message, DOWNLOAD_FAILED_REPLY)
        return

    try:
        found_ids = extract_patient_ids(pdf_bytes)
    except Exception:  # noqa: BLE001 - unreadable PDF: fall back to the phone number
        logger.exception("failed to extract text from PDF for %s", patient.id)
        found_ids = set()

    if found_ids and patient.id not in found_ids:
        logger.error(
            "patient id mismatch: sender %s (%s) sent a document for %s",
            patient.id,
            patient.phone,
            sorted(found_ids),
        )
        _reply(client, message, MISMATCH_REPLY)
        return

    settings = get_settings()
    digest, path = save_received_result(settings.received_dir, patient.id, pdf_bytes)

    session = get_sessionmaker()()
    try:
        _record_received(session, patient.id, message, digest, path)

        if not patient.authorized:
            _reply(client, message, NOT_AVAILABLE_REPLY)
            return

        prescription_path = Path(settings.doctor_files_dir) / patient.prescription
        if not prescription_path.is_file():
            logger.error("missing prescription file %s for %s", prescription_path, patient.id)
            _reply(client, message, NOT_AVAILABLE_REPLY)
            return

        prescription_bytes = prescription_path.read_bytes()
        prescription_sha = sha256_hex(prescription_bytes)

        state, dispatch = _claim_dispatch(session, patient.id, prescription_sha)
        if state == "sent":
            _reply(
                client,
                message,
                ALREADY_SENT_TEMPLATE.format(date=_format_date(dispatch.sent_at)),
            )
            return
        if state == "pending":
            logger.info("dispatch already pending for %s; nothing sent", patient.id)
            return

        try:
            response = client.send_document(
                message.phone_number_id,
                message.wa_id,
                prescription_bytes,
                patient.prescription,
                SENT_CAPTION,
            )
        except Exception:  # noqa: BLE001 - log, mark failed, never retry in a loop
            logger.exception("failed to send prescription to %s", patient.id)
            _mark_failed(session, dispatch)
            return

        wa_message_id = None
        try:
            wa_message_id = response["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            logger.warning("send_document response has no message id: %r", response)
        _mark_sent(session, dispatch, wa_message_id)
    finally:
        session.close()

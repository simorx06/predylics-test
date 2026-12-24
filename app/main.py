"""FastAPI entrypoint: WhatsApp webhook (GET verify + POST receive) and health.

Design goals for phase 1:
- answer the verification GET (hub.mode / hub.verify_token / hub.challenge)
- verify X-Hub-Signature-256 on every POST and reject bad signatures
- return 200 fast, then process the message in a background task
- dedupe on the WhatsApp message id before dispatching to a flow
"""

from __future__ import annotations

import hmac
import json
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from app.admin import reset_demo_data
from app.config import get_flow_for_phone_number_id, get_settings
from app.core.db import Base, get_engine, get_sessionmaker
from app.core.dedupe import mark_processed
from app.core.logging import configure_logging
from app.doctor import handler as doctor_handler
from app.doctor.config import load_doctor_config
from app.piolet import handler as piolet_handler
from app.piolet.catalog import load_catalog
from app.piolet.seed import seed_products
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.signature import verify_signature
from app.whatsapp.webhook import IncomingMessage, parse_incoming

logger = logging.getLogger(__name__)

HANDLERS = {
    "piolet": piolet_handler.handle_message,
    "doctor": doctor_handler.handle_message,
}

# Public privacy policy page. User-facing content, so it is written in French
# first, then English. Plain HTML string, no template engine.
PRIVACY_HTML = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Politique de confidentialité — Predylics WA</title>
</head>
<body>
  <h1>Politique de confidentialité — Predylics WA</h1>
  <p>
    <strong>Predylics WA</strong> est une démonstration technique (assistant
    WhatsApp réalisé pour un test technique de recrutement). Ce n'est pas un
    service commercial.
  </p>
  <h2>Données traitées</h2>
  <ul>
    <li>Le numéro de téléphone de l'expéditeur.</li>
    <li>Le contenu des messages.</li>
    <li>Les notes vocales et les fichiers PDF envoyés au numéro de démo.</li>
  </ul>
  <h2>Finalité</h2>
  <p>
    Ces données servent uniquement à faire fonctionner la démo (simulation de
    devis et de relais d'ordonnance). Aucune vente ni partage avec des tiers,
    en dehors des prestataires nécessaires au fonctionnement du service
    (Meta WhatsApp, Google Cloud, OpenAI).
  </p>
  <h2>Conservation</h2>
  <p>Les données sont supprimées à la fin du processus de recrutement.</p>
  <h2>Contact</h2>
  <p>Pour toute question : <a href="mailto:belkhalfi.mo@gmail.com">belkhalfi.mo@gmail.com</a>.</p>

  <hr>

  <h1>Privacy Policy — Predylics WA</h1>
  <p>
    <strong>Predylics WA</strong> is a technical demo (a WhatsApp assistant
    built for a recruitment technical test). It is not a commercial service.
  </p>
  <h2>Data processed</h2>
  <ul>
    <li>The sender's phone number.</li>
    <li>The content of messages.</li>
    <li>Voice notes and PDF files sent to the demo number.</li>
  </ul>
  <h2>Purpose</h2>
  <p>
    This data is used only to run the demo (quote and prescription relay
    simulation). No sale or sharing with third parties, except the processors
    needed to run it (Meta WhatsApp, Google Cloud, OpenAI).
  </p>
  <h2>Retention</h2>
  <p>Data is deleted at the end of the recruitment process.</p>
  <h2>Contact</h2>
  <p>For any question: <a href="mailto:belkhalfi.mo@gmail.com">belkhalfi.mo@gmail.com</a>.</p>
</body>
</html>
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Configure logging, ensure the schema exists, seed the catalogue."""
    settings = get_settings()
    configure_logging(settings.log_level)
    Base.metadata.create_all(get_engine())
    load_doctor_config()  # fail fast on an invalid doctor config
    session = get_sessionmaker()()
    try:
        seed_products(session, load_catalog())  # fail fast on an invalid catalogue
    finally:
        session.close()
    logger.info("service started")
    yield


app = FastAPI(title="Predylics WhatsApp service", lifespan=lifespan)


def dispatch_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Dedupe a single message, then route it to the configured flow handler."""
    session_factory = get_sessionmaker()
    session = session_factory()
    try:
        is_new = mark_processed(session, message.message_id)
    finally:
        session.close()

    if not is_new:
        logger.info("duplicate message %s ignored", message.message_id)
        return

    flow = get_flow_for_phone_number_id(message.phone_number_id)
    handler = HANDLERS.get(flow or "")
    if handler is None:
        logger.warning("no flow configured for phone_number_id %s", message.phone_number_id)
        return

    handler(message, client)


def process_payload(payload: dict[str, Any]) -> None:
    """Background task: parse a webhook payload and dispatch its messages."""
    messages = parse_incoming(payload)
    if not messages:
        return

    client = WhatsAppClient()
    for message in messages:
        try:
            dispatch_message(message, client)
        except Exception:  # noqa: BLE001 - never let one message kill the batch
            logger.exception("failed to process message %s", message.message_id)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe used by Cloud Run and the CI smoke test."""
    return {"status": "ok"}


@app.get("/privacy", response_class=HTMLResponse)
def privacy() -> str:
    """Public privacy policy page (French, user-facing)."""
    return PRIVACY_HTML


def _extract_bearer_token(header: str | None) -> str | None:
    """Return the token from an ``Authorization: Bearer <token>`` header."""
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def _admin_authorised(provided: str | None, expected: str) -> bool:
    """Constant-time check of the admin bearer token.

    The endpoint is disabled (always unauthorised) when ``ADMIN_TOKEN`` is empty.
    """
    if not expected or provided is None:
        return False
    return hmac.compare_digest(provided, expected)


@app.post("/admin/demo-reset")
def demo_reset(request: Request) -> Response:
    """Reset the demo state: stock from the catalogue + clear the demo tables.

    Protected by a bearer token (``ADMIN_TOKEN``). Returns 401 without a valid
    token, and is disabled when ``ADMIN_TOKEN`` is empty.
    """
    settings = get_settings()
    provided = _extract_bearer_token(request.headers.get("Authorization"))
    if not _admin_authorised(provided, settings.admin_token):
        logger.warning("rejected demo-reset request (missing or invalid admin token)")
        return JSONResponse({"detail": "unauthorized"}, status_code=status.HTTP_401_UNAUTHORIZED)

    session = get_sessionmaker()()
    try:
        deleted = reset_demo_data(session)
    finally:
        session.close()

    logger.info("demo reset done: %s", deleted)
    return JSONResponse({"status": "ok", "deleted": deleted})


@app.get("/webhook")
def verify_webhook(request: Request) -> Response:
    """Meta webhook verification handshake."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge", "")
    settings = get_settings()

    if (
        mode == "subscribe"
        and settings.whatsapp_verify_token
        and token == (settings.whatsapp_verify_token)
    ):
        return PlainTextResponse(content=challenge)

    logger.warning("webhook verification failed (mode=%r)", mode)
    return Response(status_code=status.HTTP_403_FORBIDDEN)


@app.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks) -> Response:
    """Receive a webhook: check the signature, then process asynchronously."""
    body = await request.body()
    settings = get_settings()
    signature = request.headers.get("X-Hub-Signature-256")

    if not verify_signature(settings.whatsapp_app_secret, body, signature):
        logger.warning("rejected webhook with invalid signature")
        return Response(status_code=status.HTTP_401_UNAUTHORIZED)

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        logger.warning("rejected webhook with invalid JSON body")
        return Response(status_code=status.HTTP_400_BAD_REQUEST)

    background_tasks.add_task(process_payload, payload)
    return Response(status_code=status.HTTP_200_OK)

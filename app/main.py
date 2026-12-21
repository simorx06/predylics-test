"""FastAPI entrypoint: WhatsApp webhook (GET verify + POST receive) and health.

Design goals for phase 1:
- answer the verification GET (hub.mode / hub.verify_token / hub.challenge)
- verify X-Hub-Signature-256 on every POST and reject bad signatures
- return 200 fast, then process the message in a background task
- dedupe on the WhatsApp message id before dispatching to a flow
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Request, Response, status
from fastapi.responses import PlainTextResponse

from app.config import get_flow_for_phone_number_id, get_settings
from app.core.db import Base, get_engine, get_sessionmaker
from app.core.dedupe import mark_processed
from app.core.logging import configure_logging
from app.doctor import handler as doctor_handler
from app.piolet import handler as piolet_handler
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.signature import verify_signature
from app.whatsapp.webhook import IncomingMessage, parse_incoming

logger = logging.getLogger(__name__)

HANDLERS = {
    "piolet": piolet_handler.handle_message,
    "doctor": doctor_handler.handle_message,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Configure logging and ensure the schema exists at startup."""
    settings = get_settings()
    configure_logging(settings.log_level)
    Base.metadata.create_all(get_engine())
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


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness probe used by Cloud Run and the CI smoke test."""
    return {"status": "ok"}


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

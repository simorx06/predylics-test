"""Exercise 1 (PIOLET) flow: the LangGraph agent wired to WhatsApp text and voice.

Phase 4 handles text; phase 5 adds voice notes. A voice note is downloaded, then
transcribed with OpenAI (no forced language), and the transcript is passed to the
same agent exactly like a typed message. The reply starts with what was understood
("J'ai compris : « ... »"). The handler records both directions in the ``messages``
table (the transcript goes in the ``transcript`` column) so the next turn has the
bot's last reply as context. A failure anywhere is logged and answered with a short
apology; the handler never crashes the background task.
"""

from __future__ import annotations

import logging

from app.core.db import get_sessionmaker
from app.piolet import agent, audit, templates, transcription
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.webhook import IncomingMessage

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 10


def _reply(client: WhatsAppClient, message: IncomingMessage, body: str) -> None:
    """Send a text reply; a failed reply must never crash the handler."""
    try:
        client.send_text(message.phone_number_id, message.wa_id, body)
    except Exception:  # noqa: BLE001 - log and continue
        logger.exception("failed to send text reply to %s", message.wa_id)


def _handle_text(message: IncomingMessage, client: WhatsAppClient, text: str) -> None:
    """Run the agent for a typed message."""
    session = get_sessionmaker()()
    try:
        history = audit.recent_messages(session, message.wa_id, HISTORY_LIMIT)
        audit.record_message(session, message.wa_id, "in", "text", text=text)
        agent.run_agent(session, message.wa_id, message.phone_number_id, text, history, client)
    except Exception:  # noqa: BLE001 - never crash the background task
        logger.exception("piolet agent failed for %s", message.wa_id)
        _reply(client, message, templates.llm_failed())
    finally:
        session.close()


def _handle_voice(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Download, transcribe and answer a voice note; never crash.

    An empty or failed transcription is logged and answered with a short French
    message asking the user to resend or type it. On success the transcript is
    stored in the ``transcript`` column and passed to the agent like typed text.
    """
    session = get_sessionmaker()()
    try:
        if not message.media_id:
            logger.warning("voice note without a media id for %s", message.wa_id)
            audit.record_message(session, message.wa_id, "in", "audio")
            _reply(client, message, templates.transcription_failed())
            return

        try:
            audio_bytes = client.download_media(message.media_id)
        except Exception:  # noqa: BLE001 - log and ask the user to resend
            logger.exception("failed to download voice note %s", message.media_id)
            audit.record_message(session, message.wa_id, "in", "audio")
            _reply(client, message, templates.transcription_failed())
            return

        try:
            transcript = transcription.transcribe(audio_bytes, message.mime_type)
        except transcription.TranscriptionError:
            logger.exception("failed to transcribe voice note for %s", message.wa_id)
            audit.record_message(session, message.wa_id, "in", "audio")
            _reply(client, message, templates.transcription_failed())
            return

        transcript = transcript.strip()
        if not transcript:
            logger.warning("empty transcript for %s", message.wa_id)
            audit.record_message(session, message.wa_id, "in", "audio")
            _reply(client, message, templates.transcription_failed())
            return

        history = audit.recent_messages(session, message.wa_id, HISTORY_LIMIT)
        audit.record_message(session, message.wa_id, "in", "audio", transcript=transcript)
        agent.run_agent(
            session,
            message.wa_id,
            message.phone_number_id,
            transcript,
            history,
            client,
            prefix=templates.understood(transcript),
        )
    except Exception:  # noqa: BLE001 - never crash the background task
        logger.exception("piolet voice handling failed for %s", message.wa_id)
        _reply(client, message, templates.llm_failed())
    finally:
        session.close()


def handle_message(message: IncomingMessage, client: WhatsAppClient) -> None:
    """Handle one inbound PIOLET message."""
    text = (message.text or "").strip()

    # Fast liveness check, no LLM.
    if text.lower() == "ping":
        _reply(client, message, "pong")
        return

    if message.type == "audio":
        _handle_voice(message, client)
        return

    if message.type != "text" or not text:
        # Non-text, non-audio media is ignored, as in phase 4.
        logger.info("piolet ignoring non-text message of type %r", message.type)
        return

    _handle_text(message, client, text)

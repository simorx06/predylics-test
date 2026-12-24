"""Parsing of inbound WhatsApp webhook payloads.

Only ``messages`` entries are handled. Status callbacks (sent, delivered, read)
live under ``value.statuses`` and are ignored because we never read them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_MEDIA_TYPES = {"audio", "document", "image", "video", "sticker"}


@dataclass
class IncomingMessage:
    """A single inbound message, normalised from the webhook payload."""

    phone_number_id: str
    wa_id: str
    message_id: str
    type: str
    text: str | None = None
    media_id: str | None = None
    filename: str | None = None
    mime_type: str | None = None


def parse_incoming(payload: dict[str, Any]) -> list[IncomingMessage]:
    """Extract inbound messages from a webhook payload (statuses ignored)."""
    messages: list[IncomingMessage] = []

    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            metadata = value.get("metadata", {}) or {}
            phone_number_id = str(metadata.get("phone_number_id", ""))

            for raw in value.get("messages", []) or []:
                msg_type = str(raw.get("type", ""))
                text: str | None = None
                media_id: str | None = None
                filename: str | None = None
                mime_type: str | None = None

                if msg_type == "text":
                    text = (raw.get("text", {}) or {}).get("body")
                elif msg_type == "document":
                    document = raw.get("document", {}) or {}
                    media_id = str(document.get("id", "")) or None
                    filename = document.get("filename")
                    mime_type = document.get("mime_type")
                elif msg_type == "audio":
                    # Voice notes carry the container in mime_type (e.g.
                    # "audio/ogg; codecs=opus"); the transcription step needs it.
                    audio = raw.get("audio", {}) or {}
                    media_id = str(audio.get("id", "")) or None
                    mime_type = audio.get("mime_type")
                elif msg_type in _MEDIA_TYPES:
                    media_id = str((raw.get(msg_type, {}) or {}).get("id", "")) or None

                messages.append(
                    IncomingMessage(
                        phone_number_id=phone_number_id,
                        wa_id=str(raw.get("from", "")),
                        message_id=str(raw.get("id", "")),
                        type=msg_type,
                        text=text,
                        media_id=media_id,
                        filename=filename,
                        mime_type=mime_type,
                    )
                )

    return messages

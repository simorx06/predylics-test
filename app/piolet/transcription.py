"""The only module that calls the OpenAI transcription API (phase 5).

It performs one job: turn a WhatsApp voice note into text. It never forces a
language, because site managers speak French, Darija or a mix. A short vocabulary
prompt biases the model towards the words this flow expects. Any failure (timeout,
API error, unusable output) is raised as ``TranscriptionError`` so the handler can
ask the user to resend or type the message instead of crashing.

WhatsApp voice notes are usually ``audio/ogg; codecs=opus``. OpenAI's transcription
API accepts ogg/opus natively, so the bytes are sent as-is with a ``.ogg`` filename.
If a real note is ever rejected, a conversion step can be added here.
"""

from __future__ import annotations

import logging

from openai import OpenAI

from app.config import get_settings

logger = logging.getLogger(__name__)

# Short vocabulary prompt: biases the model towards the words this flow expects
# (products, units, quote actions) in French or Moroccan Darija, without forcing
# a language.
VOCABULARY_PROMPT = (
    "Commande de plaques de plâtre au Maroc, en français ou en darija. "
    "Mots fréquents : bghit, dyal, jouj, tlata, rb3a, khamsa, sta, sb3a, "
    "tmenya, ts3ud, 3achra, zid, bdel, safi, lghi, kanvalidi, metre carré, "
    "m², plaque, plaques, placa, placate, placo, standard, hydrofuge, "
    "grand format, compacte, devis, je valide, annuler. "
    "Exemple : bghit sb3a metre carré dyal placate standard."
)

# WhatsApp voice notes are ogg/opus; the API accepts them natively.
DEFAULT_FILENAME = "voice.ogg"
DEFAULT_CONTENT_TYPE = "audio/ogg"

_EXTENSIONS = {
    "audio/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "audio/flac": "flac",
}


class TranscriptionError(Exception):
    """Raised when the transcription call fails, times out or returns nothing."""


def _base_mime(mime_type: str | None) -> str:
    """Strip the codec parameters, e.g. 'audio/ogg; codecs=opus' -> 'audio/ogg'."""
    return (mime_type or "").split(";", 1)[0].strip().lower()


def _filename_for(mime_type: str | None) -> str:
    """Pick a filename the API recognises from the container type (default .ogg)."""
    extension = _EXTENSIONS.get(_base_mime(mime_type))
    return f"voice.{extension}" if extension else DEFAULT_FILENAME


def transcribe(audio_bytes: bytes, mime_type: str | None = None) -> str:
    """Return the transcript of one voice note (may be empty).

    No language is forced. Raises ``TranscriptionError`` on any failure.
    """
    settings = get_settings()
    if not settings.openai_api_key:
        raise TranscriptionError("OPENAI_API_KEY is not configured")

    client = OpenAI(api_key=settings.openai_api_key, timeout=settings.transcribe_timeout_seconds)
    filename = _filename_for(mime_type)
    content_type = _base_mime(mime_type) or DEFAULT_CONTENT_TYPE

    try:
        result = client.audio.transcriptions.create(
            model=settings.transcribe_model,
            file=(filename, audio_bytes, content_type),
            prompt=VOCABULARY_PROMPT,
        )
    except Exception as exc:  # noqa: BLE001 - any failure becomes a clean resend request
        raise TranscriptionError(str(exc)) from exc

    text = (getattr(result, "text", "") or "").strip()
    if not text:
        logger.warning("transcription returned an empty result")
    return text

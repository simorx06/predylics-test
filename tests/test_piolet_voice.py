"""Phase 5 tests: voice notes for the PIOLET flow.

The transcription step is mocked (``fake_transcription``), the media download is
mocked (``fake_media_download``), the LLM is mocked (``fake_llm``) and the WhatsApp
client is mocked (``fake_whatsapp``). Everything else (the graph, the phase 3
service, the database) is real, driven through the webhook.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.models import Message, Quote
from app.piolet import templates
from app.piolet.transcription import TranscriptionError
from app.piolet.understanding import Item, Understanding

WA = "+212600000050"
PHONE_NUMBER_ID = "1529869786878140"
MEDIA_ID = "MEDIA-AUDIO"
AUDIO_BYTES = b"OggS-fake-opus-audio"

HYD_5_PLAQUES = Item(product_hint="plaques hydrofuges grand format", quantity=5, unit="pieces")


def _u(
    intent: str,
    items: list[Item] | None = None,
    quote_number: int | None = None,
) -> Understanding:
    return Understanding(intent=intent, items=items or [], quote_number=quote_number)


def _post_audio(
    client: TestClient,
    audio_payload: Callable[..., dict],
    sig_header: Callable[..., dict[str, str]],
    message_id: str,
    media_id: str = MEDIA_ID,
) -> None:
    payload = audio_payload(wa_id=WA, message_id=message_id, media_id=media_id)
    body = json.dumps(payload).encode("utf-8")
    response = client.post("/webhook", content=body, headers=sig_header(body))
    assert response.status_code == 200


def test_exact_voice_journey(
    client,
    fake_whatsapp,
    fake_llm,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["downloads"][MEDIA_ID] = AUDIO_BYTES

    fake_transcription.push("Il me faut sept mètres carrés de plaques standard")
    fake_llm.push(_u("new_request", [Item(product_hint="plaques standard", quantity=7, unit="m2")]))
    _post_audio(client, audio_payload, sig_header, "wamid.V1")
    body = fake_whatsapp[-1]["body"]
    assert body.startswith("J'ai compris : « Il me faut sept mètres carrés de plaques standard »")
    assert "Devis 1 •" in body
    assert "27,60 €" in body

    fake_transcription.push("Non, finalement cinq plaques hydrofuges grand format")
    fake_llm.push(_u("modify_replace", [HYD_5_PLAQUES]))
    _post_audio(client, audio_payload, sig_header, "wamid.V2")
    body = fake_whatsapp[-1]["body"]
    assert body.startswith(
        "J'ai compris : « Non, finalement cinq plaques hydrofuges grand format »"
    )
    assert "Devis 2 • Remplace le devis 1." in body
    assert "74,00 €" in body

    fake_transcription.push("Je valide le devis 2")
    fake_llm.push(_u("validate", quote_number=2))
    _post_audio(client, audio_payload, sig_header, "wamid.V3")
    body = fake_whatsapp[-1]["body"]
    assert body.startswith("J'ai compris : « Je valide le devis 2 »")
    assert "Votre commande est confirmée !" in body


def test_empty_transcript_asks_to_resend(
    client,
    fake_whatsapp,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["downloads"][MEDIA_ID] = AUDIO_BYTES
    fake_transcription.push("   ")
    _post_audio(client, audio_payload, sig_header, "wamid.E1")
    assert fake_whatsapp[-1]["body"] == templates.transcription_failed()
    assert piolet_session.query(Quote).count() == 0


def test_transcription_failure_asks_to_resend(
    client,
    fake_whatsapp,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["downloads"][MEDIA_ID] = AUDIO_BYTES
    fake_transcription.push(TranscriptionError("boom"))
    _post_audio(client, audio_payload, sig_header, "wamid.F1")
    assert fake_whatsapp[-1]["body"] == templates.transcription_failed()
    assert piolet_session.query(Quote).count() == 0


def test_download_failure_asks_to_resend(
    client,
    fake_whatsapp,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["fail"] = True
    _post_audio(client, audio_payload, sig_header, "wamid.D1")
    assert fake_whatsapp[-1]["body"] == templates.transcription_failed()
    assert fake_transcription.calls == []


def test_transcript_stored_in_messages(
    client,
    fake_whatsapp,
    fake_llm,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["downloads"][MEDIA_ID] = AUDIO_BYTES
    fake_transcription.push("sept mètres carrés de standard")
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _post_audio(client, audio_payload, sig_header, "wamid.S1")

    piolet_session.expire_all()
    row = (
        piolet_session.query(Message)
        .filter(Message.direction == "in")
        .order_by(Message.id.desc())
        .first()
    )
    assert row is not None
    assert row.type == "audio"
    assert row.transcript == "sept mètres carrés de standard"
    assert row.text is None


def test_transcription_receives_audio_and_mime(
    client,
    fake_whatsapp,
    fake_llm,
    fake_transcription,
    fake_media_download,
    audio_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_media_download["downloads"][MEDIA_ID] = AUDIO_BYTES
    fake_transcription.push("7 m² standard")
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _post_audio(client, audio_payload, sig_header, "wamid.M1")

    call = fake_transcription.calls[0]
    assert call["audio_bytes"] == AUDIO_BYTES
    assert call["mime_type"] == "audio/ogg; codecs=opus"


def test_non_audio_media_ignored(
    client,
    fake_whatsapp,
    fake_transcription,
    document_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    payload = document_payload(wa_id=WA, message_id="wamid.IMG1")
    body = json.dumps(payload).encode("utf-8")
    response = client.post("/webhook", content=body, headers=sig_header(body))
    assert response.status_code == 200
    assert fake_whatsapp == []
    assert fake_transcription.calls == []


def test_text_still_works_without_prefix(
    client,
    fake_whatsapp,
    fake_llm,
    text_payload,
    sig_header,
    piolet_flow,
    piolet_session,
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    payload = text_payload("7 m² standard", wa_id=WA, message_id="wamid.T1")
    body = json.dumps(payload).encode("utf-8")
    client.post("/webhook", content=body, headers=sig_header(body))
    reply = fake_whatsapp[-1]["body"]
    assert "Devis 1 •" in reply
    assert not reply.startswith("J'ai compris")


# --- Unit tests for the transcription module (OpenAI client mocked) ---------


class _FakeTranscriptions:
    def __init__(self, result=None, error=None) -> None:
        self.result = result
        self.error = error
        self.kwargs: dict | None = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        return self.result


class _FakeOpenAI:
    def __init__(self, transcriptions: _FakeTranscriptions) -> None:
        self.audio = SimpleNamespace(transcriptions=transcriptions)


def test_transcribe_uses_model_prompt_and_ogg(monkeypatch):
    from app.piolet import transcription

    settings = transcription.get_settings()
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    monkeypatch.setattr(settings, "transcribe_model", "gpt-4o-transcribe")

    transcriptions = _FakeTranscriptions(result=SimpleNamespace(text="  sept mètres carrés  "))
    monkeypatch.setattr(transcription, "OpenAI", lambda **kwargs: _FakeOpenAI(transcriptions))

    text = transcription.transcribe(AUDIO_BYTES, "audio/ogg; codecs=opus")

    assert text == "sept mètres carrés"
    assert transcriptions.kwargs is not None
    assert transcriptions.kwargs["model"] == "gpt-4o-transcribe"
    assert transcriptions.kwargs["prompt"] == transcription.VOCABULARY_PROMPT
    # The prompt primes both French and Moroccan Darija vocabulary.
    assert "darija" in transcription.VOCABULARY_PROMPT
    assert "bghit" in transcription.VOCABULARY_PROMPT
    assert "placate" in transcription.VOCABULARY_PROMPT
    assert "language" not in transcriptions.kwargs
    filename, data, content_type = transcriptions.kwargs["file"]
    assert filename == "voice.ogg"
    assert data == AUDIO_BYTES
    assert content_type == "audio/ogg"


def test_transcribe_raises_on_api_error(monkeypatch):
    from app.piolet import transcription

    settings = transcription.get_settings()
    monkeypatch.setattr(settings, "openai_api_key", "test-key")

    transcriptions = _FakeTranscriptions(error=RuntimeError("boom"))
    monkeypatch.setattr(transcription, "OpenAI", lambda **kwargs: _FakeOpenAI(transcriptions))

    with pytest.raises(transcription.TranscriptionError):
        transcription.transcribe(AUDIO_BYTES, "audio/ogg")


def test_transcribe_raises_without_api_key(monkeypatch):
    from app.piolet import transcription

    settings = transcription.get_settings()
    monkeypatch.setattr(settings, "openai_api_key", "")

    with pytest.raises(transcription.TranscriptionError):
        transcription.transcribe(AUDIO_BYTES, "audio/ogg")

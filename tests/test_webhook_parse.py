"""Parsing of webhook payloads: only messages, never statuses."""

from __future__ import annotations

from collections.abc import Callable

from app.whatsapp.webhook import parse_incoming


def test_extracts_text_message(text_payload: Callable[..., dict]) -> None:
    messages = parse_incoming(text_payload("bonjour"))
    assert len(messages) == 1
    message = messages[0]
    assert message.text == "bonjour"
    assert message.wa_id == "+212600000001"
    assert message.phone_number_id == "1529869786878140"
    assert message.type == "text"


def test_ignores_status_callbacks() -> None:
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "metadata": {"phone_number_id": "1529869786878140"},
                            "statuses": [{"id": "wamid.X", "status": "read"}],
                        }
                    }
                ]
            }
        ]
    }
    assert parse_incoming(payload) == []


def test_extracts_audio_media_id() -> None:
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "metadata": {"phone_number_id": "1529869786878140"},
                            "messages": [
                                {
                                    "from": "+212600000001",
                                    "id": "wamid.AUDIO",
                                    "type": "audio",
                                    "audio": {"id": "MEDIA123", "voice": True},
                                }
                            ],
                        }
                    }
                ]
            }
        ]
    }
    messages = parse_incoming(payload)
    assert len(messages) == 1
    assert messages[0].type == "audio"
    assert messages[0].media_id == "MEDIA123"
    assert messages[0].text is None

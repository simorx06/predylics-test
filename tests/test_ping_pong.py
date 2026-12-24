"""End-to-end webhook tests for phase 1: ping -> pong, once.

Phase 4 wires the agent into the same handler, so a non-ping text now gets an
agent reply (with the LLM mocked).
"""

from __future__ import annotations

import json
from collections.abc import Callable

from fastapi.testclient import TestClient

from app.piolet import templates
from app.piolet.understanding import Understanding


def test_ping_gets_pong(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    text_payload: Callable[..., dict],
    sig_header: Callable[..., dict[str, str]],
    piolet_flow: None,
) -> None:
    payload = text_payload("ping", message_id="wamid.PING1")
    body = json.dumps(payload).encode("utf-8")

    response = client.post("/webhook", content=body, headers=sig_header(body))

    assert response.status_code == 200
    assert fake_whatsapp == [
        {
            "phone_number_id": "1529869786878140",
            "to": "+212600000001",
            "body": "pong",
        }
    ]


def test_duplicate_ping_is_handled_once(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    text_payload: Callable[..., dict],
    sig_header: Callable[..., dict[str, str]],
    piolet_flow: None,
) -> None:
    payload = text_payload("ping", message_id="wamid.PING-DUP")
    body = json.dumps(payload).encode("utf-8")

    first = client.post("/webhook", content=body, headers=sig_header(body))
    second = client.post("/webhook", content=body, headers=sig_header(body))

    assert first.status_code == 200
    assert second.status_code == 200
    assert len(fake_whatsapp) == 1


def test_bad_signature_is_rejected(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    text_payload: Callable[..., dict],
) -> None:
    payload = text_payload("ping", message_id="wamid.BADSIG")
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "X-Hub-Signature-256": "sha256=deadbeef",
        "Content-Type": "application/json",
    }

    response = client.post("/webhook", content=body, headers=headers)

    assert response.status_code == 401
    assert fake_whatsapp == []


def test_non_ping_gets_an_agent_reply(
    client: TestClient,
    fake_whatsapp: list[dict[str, str]],
    fake_llm,
    text_payload: Callable[..., dict],
    sig_header: Callable[..., dict[str, str]],
    piolet_flow: None,
) -> None:
    fake_llm.push(Understanding(intent="other", items=[], quote_number=None))
    payload = text_payload("bonjour", message_id="wamid.HELLO")
    body = json.dumps(payload).encode("utf-8")

    response = client.post("/webhook", content=body, headers=sig_header(body))

    assert response.status_code == 200
    assert fake_whatsapp == [
        {
            "phone_number_id": "1529869786878140",
            "to": "+212600000001",
            "body": templates.off_topic(),
        }
    ]

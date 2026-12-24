"""End-to-end tests of the exact journey and the Exercise 1 acceptance cases.

The LLM is mocked (``fake_llm``) and the WhatsApp client is mocked
(``fake_whatsapp``). Everything else (the graph, the phase 3 service, the
database) is real, driven through the webhook.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from fastapi.testclient import TestClient

from app.core.models import Order, Product
from app.piolet import templates
from app.piolet.llm import UnderstandingError
from app.piolet.understanding import Item, Understanding

WA = "+212600000040"
PHONE_NUMBER_ID = "1529869786878140"


HYD_5 = Item(product_hint="hydrofuge grand format", quantity=5, unit="pieces")
HYD_5_PLAQUES = Item(product_hint="plaques hydrofuges grand format", quantity=5, unit="pieces")


def _u(
    intent: str,
    items: list[Item] | None = None,
    quote_number: int | None = None,
) -> Understanding:
    return Understanding(intent=intent, items=items or [], quote_number=quote_number)


def _post(
    client: TestClient,
    text_payload: Callable[..., dict],
    sig_header: Callable[..., dict[str, str]],
    text: str,
    message_id: str,
) -> None:
    payload = text_payload(text, wa_id=WA, message_id=message_id, phone_number_id=PHONE_NUMBER_ID)
    body = json.dumps(payload).encode("utf-8")
    response = client.post("/webhook", content=body, headers=sig_header(body))
    assert response.status_code == 200


def test_exact_text_journey(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="plaques standard", quantity=7, unit="m2")]))
    _post(
        client,
        text_payload,
        sig_header,
        "Il me faut sept mètres carrés de plaques standard",
        "wamid.J1",
    )
    assert "Devis 1 •" in fake_whatsapp[-1]["body"]
    assert "27,60 €" in fake_whatsapp[-1]["body"]

    fake_llm.push(_u("modify_replace", [HYD_5_PLAQUES]))
    _post(
        client,
        text_payload,
        sig_header,
        "Non, finalement cinq plaques hydrofuges grand format",
        "wamid.J2",
    )
    assert "Devis 2 • Remplace le devis 1." in fake_whatsapp[-1]["body"]
    assert "74,00 €" in fake_whatsapp[-1]["body"]

    fake_llm.push(_u("validate", quote_number=2))
    _post(client, text_payload, sig_header, "Je valide le devis 2", "wamid.J3")
    assert "Votre commande est confirmée !" in fake_whatsapp[-1]["body"]


def test_ambiguous_then_hydrofuge_format(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="plaques", quantity=None, unit=None)]))
    _post(client, text_payload, sig_header, "Il me faut des plaques", "wamid.A1")
    assert "Quelle plaque souhaitez-vous ?" in fake_whatsapp[-1]["body"]

    fake_llm.push(_u("new_request", [Item(product_hint="hydrofuge", quantity=None, unit=None)]))
    _post(client, text_payload, sig_header, "hydrofuge", "wamid.A2")
    assert "grand format" in fake_whatsapp[-1]["body"]
    assert "compacte" in fake_whatsapp[-1]["body"]


def test_number_without_unit_asks(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit=None)]))
    _post(client, text_payload, sig_header, "il me faut 7 standard", "wamid.U1")
    assert fake_whatsapp[-1]["body"] == templates.ask_unit(7)


def test_change_of_mind_twice(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _post(client, text_payload, sig_header, "7 m² standard", "wamid.C1")
    fake_llm.push(_u("modify_replace", [HYD_5]))
    _post(client, text_payload, sig_header, "Non, finalement 5 HYD", "wamid.C2")
    fake_llm.push(_u("modify_replace", [Item(product_hint="compacte", quantity=3, unit="pieces")]))
    _post(client, text_payload, sig_header, "Non, finalement 3 compacte", "wamid.C3")
    assert "Devis 3 • Remplace le devis 2." in fake_whatsapp[-1]["body"]


def test_validate_superseded_quote_refused(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _post(client, text_payload, sig_header, "7 m² standard", "wamid.R1")
    fake_llm.push(_u("modify_replace", [HYD_5]))
    _post(client, text_payload, sig_header, "Non, finalement 5 HYD", "wamid.R2")
    fake_llm.push(_u("validate", quote_number=1))
    _post(client, text_payload, sig_header, "Je valide le devis 1", "wamid.R3")
    body = fake_whatsapp[-1]["body"]
    assert "Le devis 1 n'est plus valable" in body
    assert "devis 2" in body


def test_fifteen_hyd_offers_alternative(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(
        _u("new_request", [Item(product_hint="hydrofuge grand format", quantity=15, unit="pieces")])
    )
    _post(client, text_payload, sig_header, "15 HYD", "wamid.S1")
    body = fake_whatsapp[-1]["body"]
    assert "12 HYD + 6 MINI" in body
    assert "9 m²" in body


def test_unknown_product(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="ciment", quantity=5, unit="pieces")]))
    _post(client, text_payload, sig_header, "5 sacs de ciment", "wamid.X1")
    body = fake_whatsapp[-1]["body"]
    assert "Je ne trouve pas « ciment »" in body
    assert "Plaque standard (STD)" in body


def test_off_topic_question(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("question"))
    _post(client, text_payload, sig_header, "Quels produits avez-vous ?", "wamid.Q1")
    body = fake_whatsapp[-1]["body"]
    assert "9,20 €" in body
    assert "14,80 €" in body
    assert "8,90 €" in body


def test_cancel_reserves_nothing(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _post(client, text_payload, sig_header, "7 m² standard", "wamid.CN1")
    fake_llm.push(_u("cancel"))
    _post(client, text_payload, sig_header, "Annuler", "wamid.CN2")
    body = fake_whatsapp[-1]["body"]
    assert "annulé" in body
    assert "Aucune réservation" in body
    piolet_session.expire_all()
    assert piolet_session.query(Order).count() == 0
    assert piolet_session.get(Product, "STD").stock == 40


def test_validation_twice_one_order(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(
        _u("new_request", [Item(product_hint="hydrofuge grand format", quantity=5, unit="pieces")])
    )
    _post(client, text_payload, sig_header, "5 HYD", "wamid.V1")
    fake_llm.push(_u("validate", quote_number=1))
    _post(client, text_payload, sig_header, "Je valide le devis 1", "wamid.V2")
    assert "Votre commande est confirmée !" in fake_whatsapp[-1]["body"]

    fake_llm.push(_u("validate", quote_number=1))
    _post(client, text_payload, sig_header, "Je valide le devis 1", "wamid.V3")
    assert "déjà confirmée" in fake_whatsapp[-1]["body"]

    piolet_session.expire_all()
    assert piolet_session.query(Order).count() == 1
    assert piolet_session.get(Product, "HYD").stock == 7


def test_duplicate_webhook_handled_once(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    payload = text_payload(
        "7 m² standard", wa_id=WA, message_id="wamid.DUP", phone_number_id=PHONE_NUMBER_ID
    )
    body = json.dumps(payload).encode("utf-8")

    client.post("/webhook", content=body, headers=sig_header(body))
    client.post("/webhook", content=body, headers=sig_header(body))

    assert len(fake_whatsapp) == 1


def test_llm_failure_apologises(
    client, fake_whatsapp, fake_llm, text_payload, sig_header, piolet_flow, piolet_session
):
    fake_llm.push(UnderstandingError("timeout"))
    _post(client, text_payload, sig_header, "7 m² standard", "wamid.F1")
    assert fake_whatsapp[-1]["body"] == templates.llm_failed()

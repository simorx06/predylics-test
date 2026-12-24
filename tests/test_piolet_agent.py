"""Unit tests for the PIOLET agent graph, with the LLM mocked.

Each test scripts the understanding step (``fake_llm``) and asserts the reply
comes from the phase 3 templates, never from the LLM.
"""

from __future__ import annotations

from app.core.models import Order, Product
from app.piolet import agent, audit, templates
from app.piolet.llm import UnderstandingError
from app.piolet.understanding import Item, Understanding
from app.whatsapp.client import WhatsAppClient

WA = "+212600000030"
PHONE_NUMBER_ID = "1529869786878140"


HYD_5 = Item(product_hint="hydrofuge grand format", quantity=5, unit="pieces")


def _u(
    intent: str,
    items: list[Item] | None = None,
    quote_number: int | None = None,
) -> Understanding:
    return Understanding(intent=intent, items=items or [], quote_number=quote_number)


def _run(session, text: str, wa_id: str = WA, history: list[dict[str, str]] | None = None) -> str:
    # The handler records the inbound message before running the agent; mimic it.
    audit.record_message(session, wa_id, "in", "text", text=text)
    client = WhatsAppClient()
    return agent.run_agent(session, wa_id, PHONE_NUMBER_ID, text, history or [], client)


def test_new_request_quotes(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    reply = _run(piolet_session, "7 m² standard")
    assert "Devis 1 •" in reply
    assert "27,60 €" in reply
    assert fake_whatsapp[-1]["body"] == reply


def test_modify_replace_supersedes(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _run(piolet_session, "7 m² standard")
    fake_llm.push(_u("modify_replace", [HYD_5]))
    reply = _run(piolet_session, "Non, finalement cinq plaques hydrofuges grand format")
    assert "Devis 2 • Remplace le devis 1." in reply
    assert "74,00 €" in reply


def test_modify_add_merges(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _run(piolet_session, "7 m² standard")
    fake_llm.push(_u("modify_add", [Item(product_hint="standard", quantity=2, unit="pieces")]))
    reply = _run(piolet_session, "Ajoutez aussi 2 standard")
    assert reply.count("Plaque standard") == 1
    assert "5 pièces" in reply
    assert "46,00 €" in reply


def test_validate_confirms(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [HYD_5]))
    _run(piolet_session, "5 HYD")
    fake_llm.push(_u("validate", quote_number=1))
    reply = _run(piolet_session, "Je valide le devis 1")
    assert "Votre commande est confirmée !" in reply
    assert piolet_session.get(Product, "HYD").stock == 7


def test_cancel_cancels(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _run(piolet_session, "7 m² standard")
    fake_llm.push(_u("cancel"))
    reply = _run(piolet_session, "Annuler")
    assert "annulé" in reply
    assert "Aucune réservation" in reply
    assert piolet_session.query(Order).count() == 0


def test_question_answers_from_catalogue(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("question"))
    reply = _run(piolet_session, "Quels produits avez-vous ?")
    assert "Plaque standard (STD)" in reply
    assert "9,20 €" in reply
    assert "14,80 €" in reply
    assert "8,90 €" in reply


def test_other_redirects(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("other"))
    reply = _run(piolet_session, "bonjour")
    assert reply == templates.off_topic()


def test_ambiguous_product_asks(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="plaques", quantity=None, unit=None)]))
    reply = _run(piolet_session, "Il me faut des plaques")
    assert "Quelle plaque souhaitez-vous ?" in reply
    assert "STD" in reply and "HYD" in reply and "MINI" in reply


def test_hydrofuge_alone_asks_format(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="hydrofuge", quantity=None, unit=None)]))
    reply = _run(piolet_session, "hydrofuge")
    assert "grand format" in reply
    assert "compacte" in reply


def test_missing_unit_asks(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit=None)]))
    reply = _run(piolet_session, "il me faut 7 standard")
    assert reply == templates.ask_unit(7)


def test_unknown_product_lists_catalogue(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="ciment", quantity=5, unit="pieces")]))
    reply = _run(piolet_session, "5 sacs de ciment")
    assert "Je ne trouve pas « ciment »" in reply
    assert "Plaque standard (STD)" in reply


def test_empty_items_asks_which_product(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request"))
    reply = _run(piolet_session, "je veux commander")
    assert "Quelle plaque souhaitez-vous ?" in reply


def test_llm_failure_apologises(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(UnderstandingError("timeout"))
    reply = _run(piolet_session, "7 m² standard")
    assert reply == templates.llm_failed()
    assert fake_whatsapp[-1]["body"] == templates.llm_failed()


def test_context_includes_history_and_active_quote(piolet_session, fake_llm, fake_whatsapp):
    fake_llm.push(_u("new_request", [Item(product_hint="standard", quantity=7, unit="m2")]))
    _run(piolet_session, "7 m² standard")
    # The handler loads the recent messages before each turn; mimic that here.
    history = audit.recent_messages(piolet_session, WA)
    fake_llm.push(_u("validate", quote_number=1))
    _run(piolet_session, "Je valide le devis 1", history=history)

    second_call = fake_llm.calls[1]
    assert second_call["active_quote"] is not None
    assert "Devis 1" in second_call["active_quote"]
    assert any(entry["direction"] == "out" for entry in second_call["history"])
    assert any("7 m² standard" in entry["text"] for entry in second_call["history"])


def test_reply_price_comes_from_catalogue_not_llm(piolet_session, fake_llm, fake_whatsapp):
    # The LLM's hint carries a fake price; the reply must use the catalogue price.
    fake_llm.push(
        _u("new_request", [Item(product_hint="standard à 1,00 €", quantity=1, unit="pieces")])
    )
    reply = _run(piolet_session, "1 standard à 1,00 €")
    assert "9,20 €" in reply
    assert "1,00 €" not in reply

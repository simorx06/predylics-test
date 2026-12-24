"""The LangGraph agent for the PIOLET flow (phase 4: text only).

The graph turns one inbound text message into one reply:

    ingest -> understand -> (resolve -> clarify | quote
                             | validate | cancel | answer) -> respond

The LLM only understands language (``understand``). Every price, quantity, stock
check, quote number and reply string comes from the phase 3 service and the
templates. Conversation state lives in Postgres (the ``messages`` and ``quotes``
tables), so a restart loses nothing.
"""

from __future__ import annotations

import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.core.models import Product
from app.piolet import audit, llm, quotes, service, templates
from app.piolet.catalog import load_catalog
from app.piolet.service import ResolveResult
from app.piolet.understanding import Understanding
from app.whatsapp.client import WhatsAppClient

logger = logging.getLogger(__name__)

REQUEST_INTENTS = ("new_request", "modify_replace", "modify_add")


class AgentState(TypedDict, total=False):
    """State passed between graph nodes for one message."""

    session: Session
    client: WhatsAppClient
    wa_id: str
    phone_number_id: str
    text: str
    history: list[dict[str, str]]
    prefix: str | None
    active_quote: str | None
    understanding: Understanding | None
    resolve: ResolveResult | None
    reply: str
    error: bool


def _ingest(state: AgentState) -> AgentState:
    """Load the active quote as context (the text is already in the state)."""
    session = state["session"]
    quote = service.get_active_quote(session, state["wa_id"])
    active = quotes.render(session, quote) if quote is not None else None
    return {"active_quote": active}


def _understand(state: AgentState) -> AgentState:
    """Call the LLM for structured understanding; never crash on failure."""
    try:
        understanding = llm.understand(
            state["text"], state.get("history", []), state.get("active_quote")
        )
    except llm.UnderstandingError:
        logger.exception("LLM understanding failed for %s", state["wa_id"])
        return {"error": True, "reply": templates.llm_failed()}
    return {"understanding": understanding, "error": False}


def _resolve(state: AgentState) -> AgentState:
    """Map the LLM's hints to catalogue refs and compute lines (plain code)."""
    understanding = state["understanding"]
    assert understanding is not None  # set by _understand on the success path
    items = [item.model_dump() for item in understanding.items]
    if not items:
        catalog = load_catalog()
        return {
            "resolve": ResolveResult(
                "needs_clarification", message=templates.ask_which_product(catalog.products)
            )
        }
    return {"resolve": service.resolve_request(items)}


def _clarify(state: AgentState) -> AgentState:
    """Ask the single question the resolver produced."""
    result = state["resolve"]
    assert result is not None
    return {"reply": result.message or templates.off_topic()}


def _quote(state: AgentState) -> AgentState:
    """Compute, check stock, supersede the old quote and save the new one."""
    understanding = state["understanding"]
    result = state["resolve"]
    assert understanding is not None and result is not None
    mode = "add" if understanding.intent == "modify_add" else "replace"
    quote_result = service.build_quote(state["session"], state["wa_id"], result.lines, mode=mode)
    return {"reply": quote_result.message}


def _validate(state: AgentState) -> AgentState:
    """Re-check stock, reserve it and create the order."""
    understanding = state["understanding"]
    assert understanding is not None
    result = service.validate_quote(state["session"], state["wa_id"], understanding.quote_number)
    return {"reply": result.message}


def _cancel(state: AgentState) -> AgentState:
    """Cancel the active quote; nothing is reserved."""
    result = service.cancel_quote(state["session"], state["wa_id"])
    return {"reply": result.message}


def _answer(state: AgentState) -> AgentState:
    """Catalogue or off-topic answer, always from a template (never the LLM)."""
    understanding = state["understanding"]
    assert understanding is not None
    if understanding.intent == "question":
        catalog = load_catalog()
        stock_by_ref = {product.ref: product.stock for product in state["session"].query(Product)}
        return {"reply": templates.catalogue_answer(catalog.products, stock_by_ref)}
    return {"reply": templates.off_topic()}


def _respond(state: AgentState) -> AgentState:
    """Send the reply and record it in the audit trail.

    ``prefix`` (set for voice notes) is prepended so the reply starts with what
    was understood, e.g. "J'ai compris : « ... »".
    """
    reply = state.get("reply") or templates.off_topic()
    prefix = state.get("prefix")
    if prefix:
        reply = f"{prefix}\n\n{reply}"
    try:
        state["client"].send_text(state["phone_number_id"], state["wa_id"], reply)
    except Exception:  # noqa: BLE001 - a failed send must never crash the handler
        logger.exception("failed to send reply to %s", state["wa_id"])
    audit.record_message(state["session"], state["wa_id"], "out", "text", text=reply)
    return {"reply": reply}


def _route_after_understand(state: AgentState) -> str:
    """Route by intent, or straight to respond when understanding failed."""
    if state.get("error"):
        return "respond"
    understanding = state["understanding"]
    assert understanding is not None
    if understanding.intent in REQUEST_INTENTS:
        return "resolve"
    if understanding.intent == "validate":
        return "validate"
    if understanding.intent == "cancel":
        return "cancel"
    return "answer"


def _route_after_resolve(state: AgentState) -> str:
    """Quote when the request is complete, otherwise ask one question."""
    result = state["resolve"]
    assert result is not None
    if result.status == "ok" and result.lines:
        return "quote"
    return "clarify"


def build_graph():
    """Build and compile the agent graph."""
    graph = StateGraph(AgentState)
    graph.add_node("ingest", _ingest)
    graph.add_node("understand", _understand)
    graph.add_node("resolve", _resolve)
    graph.add_node("clarify", _clarify)
    graph.add_node("quote", _quote)
    graph.add_node("validate", _validate)
    graph.add_node("cancel", _cancel)
    graph.add_node("answer", _answer)
    graph.add_node("respond", _respond)

    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "understand")
    graph.add_conditional_edges(
        "understand",
        _route_after_understand,
        {
            "resolve": "resolve",
            "validate": "validate",
            "cancel": "cancel",
            "answer": "answer",
            "respond": "respond",
        },
    )
    graph.add_conditional_edges(
        "resolve", _route_after_resolve, {"quote": "quote", "clarify": "clarify"}
    )
    for node in ("clarify", "quote", "validate", "cancel", "answer"):
        graph.add_edge(node, "respond")
    graph.add_edge("respond", END)
    return graph.compile()


_GRAPH = build_graph()


def run_agent(
    session: Session,
    wa_id: str,
    phone_number_id: str,
    text: str,
    history: list[dict[str, str]],
    client: WhatsAppClient,
    prefix: str | None = None,
) -> str:
    """Run the graph for one message and return the reply that was sent.

    ``prefix`` is prepended to the reply; voice notes use it so the reply starts
    with what was understood. It is ``None`` for typed messages.
    """
    state: AgentState = {
        "session": session,
        "client": client,
        "wa_id": wa_id,
        "phone_number_id": phone_number_id,
        "text": text,
        "history": history,
        "prefix": prefix,
    }
    result = _GRAPH.invoke(state)
    return result.get("reply", "")

"""WhatsApp Cloud API client.

Phase 1 implements ``send_text`` for real. ``download_media`` and
``send_document`` are declared here for later phases (5 and 2) so the interface
is stable; they raise ``NotImplementedError`` until then.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


class WhatsAppClient:
    """Minimal client for the WhatsApp Cloud API."""

    def __init__(
        self,
        access_token: str | None = None,
        graph_version: str | None = None,
        http_client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        settings = get_settings()
        self._access_token = access_token or settings.whatsapp_access_token
        self._graph_version = graph_version or settings.whatsapp_graph_version
        self._http_client = http_client
        self._timeout = timeout

    def _url(self, phone_number_id: str, suffix: str) -> str:
        return f"{GRAPH_BASE_URL}/{self._graph_version}/{phone_number_id}/{suffix}"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token}"}

    def _post(self, phone_number_id: str, suffix: str, payload: dict[str, Any]) -> dict:
        url = self._url(phone_number_id, suffix)
        if self._http_client is not None:
            response = self._http_client.post(url, json=payload, headers=self._headers())
        else:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, json=payload, headers=self._headers())
        response.raise_for_status()
        return response.json()

    def send_text(self, phone_number_id: str, to: str, body: str) -> dict:
        """Send a plain text message to the recipient's wa_id."""
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        return self._post(phone_number_id, "messages", payload)

    def send_document(self, *args: Any, **kwargs: Any) -> dict:
        """Send a document message. Implemented in phase 2."""
        raise NotImplementedError("send_document is implemented in phase 2")

    def download_media(self, *args: Any, **kwargs: Any) -> bytes:
        """Download media in two steps. Implemented in phase 5."""
        raise NotImplementedError("download_media is implemented in phase 5")

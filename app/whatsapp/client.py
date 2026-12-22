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

    def send_document(
        self,
        phone_number_id: str,
        to: str,
        pdf_bytes: bytes,
        filename: str,
        caption: str = "",
    ) -> dict:
        """Upload a PDF to the media endpoint, then send it as a document."""
        upload_url = self._url(phone_number_id, "media")
        files = {"file": (filename, pdf_bytes, "application/pdf")}
        data = {"messaging_product": "whatsapp", "type": "application/pdf"}
        if self._http_client is not None:
            upload = self._http_client.post(
                upload_url, data=data, files=files, headers=self._headers()
            )
        else:
            with httpx.Client(timeout=self._timeout) as client:
                upload = client.post(upload_url, data=data, files=files, headers=self._headers())
        upload.raise_for_status()
        media_id = upload.json()["id"]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "document",
            "document": {"id": media_id, "filename": filename, "caption": caption},
        }
        return self._post(phone_number_id, "messages", payload)

    def download_media(self, media_id: str) -> bytes:
        """Download media in two steps: resolve the URL, then fetch the bytes."""
        metadata_url = f"{GRAPH_BASE_URL}/{self._graph_version}/{media_id}"
        if self._http_client is not None:
            metadata = self._http_client.get(metadata_url, headers=self._headers())
        else:
            with httpx.Client(timeout=self._timeout) as client:
                metadata = client.get(metadata_url, headers=self._headers())
        metadata.raise_for_status()
        media_url = metadata.json()["url"]

        if self._http_client is not None:
            response = self._http_client.get(media_url, headers=self._headers())
        else:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.get(media_url, headers=self._headers())
        response.raise_for_status()
        return response.content

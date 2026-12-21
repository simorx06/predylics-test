"""Verification of Meta's ``X-Hub-Signature-256`` header.

Every POST must carry an HMAC-SHA256 of the raw request body keyed with the
Meta app secret. Requests without a valid signature are rejected.
"""

from __future__ import annotations

import hashlib
import hmac

_PREFIX = "sha256="


def verify_signature(app_secret: str, body: bytes, signature_header: str | None) -> bool:
    """Return True only if the header matches HMAC-SHA256(app_secret, body)."""
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith(_PREFIX):
        return False

    expected = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    provided = signature_header[len(_PREFIX) :]
    return hmac.compare_digest(expected, provided)

"""Unit tests for the X-Hub-Signature-256 verification."""

from __future__ import annotations

import hashlib
import hmac

from app.whatsapp.signature import verify_signature


def _sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_accepts_valid_signature() -> None:
    body = b'{"hello":"world"}'
    assert verify_signature("s3cret", body, _sign("s3cret", body)) is True


def test_rejects_wrong_secret() -> None:
    body = b'{"hello":"world"}'
    assert verify_signature("s3cret", body, _sign("other", body)) is False


def test_rejects_missing_header() -> None:
    assert verify_signature("s3cret", b"body", None) is False


def test_rejects_unknown_prefix() -> None:
    assert verify_signature("s3cret", b"body", "sha1=deadbeef") is False


def test_rejects_empty_secret() -> None:
    body = b"body"
    assert verify_signature("", body, _sign("", body)) is False

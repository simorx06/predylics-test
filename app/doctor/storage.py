"""Store received result PDFs on disk, deduplicated by content hash."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path


def sha256_hex(data: bytes) -> str:
    """Return the hex SHA-256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def save_received_result(
    received_dir: str | Path, patient_id: str, pdf_bytes: bytes
) -> tuple[str, Path]:
    """Save a received PDF once and return ``(sha256, path)``.

    The same content sent twice is stored once: the file name contains the
    hash, so an existing file is reused.
    """
    digest = sha256_hex(pdf_bytes)
    directory = Path(received_dir) / patient_id
    directory.mkdir(parents=True, exist_ok=True)

    existing = sorted(directory.glob(f"*-{digest}.pdf"))
    if existing:
        return digest, existing[0]

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: UP017
    path = directory / f"{timestamp}-{digest}.pdf"
    path.write_bytes(pdf_bytes)
    return digest, path

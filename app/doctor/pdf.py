"""Extract patient identifiers from a PDF for the safety cross-check."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader

_PATIENT_ID_RE = re.compile(r"\bP\d{2}\b")


def extract_patient_ids(pdf_bytes: bytes) -> set[str]:
    """Return every patient id found in the PDF text (e.g. ``P01``)."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    return set(_PATIENT_ID_RE.findall(text))

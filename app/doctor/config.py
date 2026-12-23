"""Doctor configuration: patients and prescriptions from a YAML file.

The file is resolved in this order:

1. ``DOCTOR_CONFIG_PATH`` when set (the secret mounted by ``deploy.sh``),
2. ``config/doctor.local.yaml`` when it exists (real numbers, git-ignored),
3. ``config/doctor.yaml`` (committed placeholders).

The file is reloaded at most every 60 seconds so an edit applies without a
restart. A bad edit at runtime keeps the last good configuration; a bad file at
startup raises so the service refuses to start.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.config import get_settings

DOCTOR_CONFIG_TTL_SECONDS = 60.0


class DoctorConfigError(Exception):
    """Raised when ``config/doctor.yaml`` is invalid."""


@dataclass(frozen=True)
class Patient:
    """One patient allowed to receive a prescription."""

    id: str
    phone: str
    prescription: str
    authorized: bool


@dataclass(frozen=True)
class DoctorConfig:
    """Validated doctor configuration."""

    phone_number_id: str
    display_name: str
    patients: tuple[Patient, ...]
    by_phone: dict[str, Patient] = field(default_factory=dict)


def normalise_phone(value: str) -> str:
    """Return an E.164-ish phone (``+`` followed by digits) for comparison."""
    digits = re.sub(r"\D", "", value or "")
    return f"+{digits}" if digits else ""


_cache: DoctorConfig | None = None
_cached_at: float = 0.0


def reset_doctor_config_cache() -> None:
    """Clear the doctor config cache (used by tests and on config changes)."""
    global _cache, _cached_at
    _cache = None
    _cached_at = 0.0


def resolve_config_path() -> Path:
    """Return the doctor config path: env override, local file, then committed."""
    settings = get_settings()
    if settings.doctor_config_path:
        return Path(settings.doctor_config_path)
    local = Path(settings.config_dir) / "doctor.local.yaml"
    if local.is_file():
        return local
    return Path(settings.config_dir) / "doctor.yaml"


def _load_raw() -> dict:
    path = resolve_config_path()
    if not path.is_file():
        raise DoctorConfigError(f"missing doctor config: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise DoctorConfigError(f"doctor config must be a mapping: {path}")
    return data


def _build(data: dict) -> DoctorConfig:
    doctor = data.get("doctor", {}) or {}
    phone_number_id = str(doctor.get("phone_number_id", "")).strip()
    display_name = str(doctor.get("display_name", "")).strip()
    if not phone_number_id:
        raise DoctorConfigError("doctor.phone_number_id is required")

    settings = get_settings()
    files_dir = Path(settings.doctor_files_dir)

    patients: list[Patient] = []
    seen_ids: set[str] = set()
    seen_phones: set[str] = set()
    for entry in data.get("patients", []) or []:
        patient_id = str(entry.get("id", "")).strip()
        phone = normalise_phone(str(entry.get("phone", "")))
        prescription = str(entry.get("prescription", "")).strip()
        authorized = bool(entry.get("authorized", False))

        if not patient_id or not phone or not prescription:
            raise DoctorConfigError(f"incomplete patient entry: {entry!r}")
        if patient_id in seen_ids:
            raise DoctorConfigError(f"duplicate patient id: {patient_id}")
        if phone in seen_phones:
            raise DoctorConfigError(f"duplicate patient phone: {phone}")
        if not (files_dir / prescription).is_file():
            raise DoctorConfigError(f"missing prescription file: {files_dir / prescription}")

        seen_ids.add(patient_id)
        seen_phones.add(phone)
        patients.append(Patient(patient_id, phone, prescription, authorized))

    by_phone = {patient.phone: patient for patient in patients}
    return DoctorConfig(phone_number_id, display_name, tuple(patients), by_phone)


def load_doctor_config(force: bool = False) -> DoctorConfig:
    """Return the validated doctor config, cached for 60 seconds."""
    global _cache, _cached_at

    now = time.monotonic()
    if not force and _cache is not None and (now - _cached_at) < DOCTOR_CONFIG_TTL_SECONDS:
        return _cache

    config = _build(_load_raw())
    _cache = config
    _cached_at = now
    return config


def load_doctor_config_safe() -> DoctorConfig:
    """Reload the config, falling back to the last good copy on a bad edit."""
    try:
        return load_doctor_config()
    except DoctorConfigError:
        if _cache is not None:
            return _cache
        raise

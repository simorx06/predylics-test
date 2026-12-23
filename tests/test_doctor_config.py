"""Doctor configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.doctor.config import (
    DoctorConfigError,
    load_doctor_config,
    normalise_phone,
    reset_doctor_config_cache,
)


def _write_config(config_dir: Path, data: dict) -> None:
    (config_dir / "doctor.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def test_valid_config_loads(doctor_config_dir) -> None:
    config = load_doctor_config(force=True)
    assert config.phone_number_id == "1529869786878140"
    assert {patient.id for patient in config.patients} == {"P01", "P02"}
    assert config.by_phone["+212600000001"].id == "P01"


def test_duplicate_phone_is_rejected(doctor_config_dir) -> None:
    config_dir, _ = doctor_config_dir
    data = yaml.safe_load((config_dir / "doctor.yaml").read_text(encoding="utf-8"))
    data["patients"][1]["phone"] = data["patients"][0]["phone"]
    _write_config(config_dir, data)
    reset_doctor_config_cache()

    with pytest.raises(DoctorConfigError):
        load_doctor_config(force=True)


def test_missing_prescription_is_rejected(doctor_config_dir) -> None:
    config_dir, _ = doctor_config_dir
    data = yaml.safe_load((config_dir / "doctor.yaml").read_text(encoding="utf-8"))
    data["patients"][0]["prescription"] = "missing.pdf"
    _write_config(config_dir, data)
    reset_doctor_config_cache()

    with pytest.raises(DoctorConfigError):
        load_doctor_config(force=True)


def test_config_edit_is_picked_up(doctor_config_dir, monkeypatch) -> None:
    config_dir, _ = doctor_config_dir
    monkeypatch.setattr("app.doctor.config.DOCTOR_CONFIG_TTL_SECONDS", 0.0)

    data = yaml.safe_load((config_dir / "doctor.yaml").read_text(encoding="utf-8"))
    data["patients"][1]["phone"] = "+212600000003"
    _write_config(config_dir, data)

    config = load_doctor_config()
    assert config.by_phone["+212600000003"].id == "P02"


def test_normalise_phone() -> None:
    assert normalise_phone("212600000001") == "+212600000001"
    assert normalise_phone("+212 600-000-001") == "+212600000001"
    assert normalise_phone("") == ""

"""Application settings and channel routing configuration.

Secrets come from environment variables (Secret Manager on Cloud Run).
The ``config/channels.yaml`` file maps a WhatsApp business phone_number_id to
the flow it runs (piolet | doctor). It is reloaded at most every 60 seconds so
edits apply without a restart.
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

CHANNELS_TTL_SECONDS = 60.0


class Settings(BaseSettings):
    """Environment-driven settings. Field names map to upper-case env vars."""

    model_config = SettingsConfigDict(extra="ignore", env_file=".env", env_file_encoding="utf-8")

    whatsapp_access_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_graph_version: str = "v21.0"

    # Bearer token protecting the demo-reset endpoint. A Secret Manager value on
    # Cloud Run. When empty the endpoint is disabled (always 401).
    admin_token: str = ""

    # LLM used only to understand language (never to compute prices or stock).
    # The key is a Secret Manager value on Cloud Run; the model name is an env
    # var so it can be switched without a code change.
    openai_api_key: str = ""
    llm_model: str = "gpt-5.4-mini"
    llm_reasoning_effort: str = "low"
    llm_timeout_seconds: float = 8.0

    # Voice-note transcription (phase 5). Same OpenAI key as the LLM. The model
    # is multilingual and is never forced to a language (French, Darija or a mix).
    transcribe_model: str = "gpt-4o-transcribe"
    transcribe_timeout_seconds: float = 15.0

    database_url: str = "sqlite:///./predylics.db"

    config_dir: str = "config"
    doctor_files_dir: str = "data/doctor"
    received_dir: str = "data/received"

    # Explicit path to the doctor config file. When empty the loader falls back
    # to config/doctor.local.yaml (if present) and then config/doctor.yaml.
    doctor_config_path: str = ""

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings loaded from the environment."""
    return Settings()


# --- Channel routing -------------------------------------------------------

_channels_cache: dict[str, str] | None = None
_channels_cached_at: float = 0.0


def reset_channels_cache() -> None:
    """Clear the channel cache (used by tests and on config changes)."""
    global _channels_cache, _channels_cached_at
    _channels_cache = None
    _channels_cached_at = 0.0


def load_channels(force: bool = False) -> dict[str, str]:
    """Return a mapping of phone_number_id -> flow, cached for 60 seconds."""
    global _channels_cache, _channels_cached_at

    now = time.monotonic()
    if (
        not force
        and _channels_cache is not None
        and (now - _channels_cached_at) < CHANNELS_TTL_SECONDS
    ):
        return _channels_cache

    settings = get_settings()
    path = Path(settings.config_dir) / "channels.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    mapping: dict[str, str] = {}
    for entry in data.get("channels", []) or []:
        phone_number_id = str(entry["phone_number_id"])
        mapping[phone_number_id] = str(entry["flow"])

    _channels_cache = mapping
    _channels_cached_at = now
    return mapping


def get_flow_for_phone_number_id(phone_number_id: str) -> str | None:
    """Return the configured flow for a business phone_number_id, or None."""
    return load_channels().get(str(phone_number_id))

"""API credential & OAuth secret storage.

Secrets are stored in the operating system credential store (Windows Credential
Manager via ``keyring``). Environment variables (``.env``) are supported for
development and take effect when no stored secret exists. Secrets are never
returned to the frontend; only a masked hint is exposed.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

SERVICE = "AI-Mechanical-Drawing-Reviewer"

ENV_KEYS = {
    "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "azure": ["AZURE_OPENAI_API_KEY", "AZURE_AI_API_KEY"],
    "google_oauth_client_id": ["GOOGLE_OAUTH_CLIENT_ID"],
    "google_oauth_client_secret": ["GOOGLE_OAUTH_CLIENT_SECRET"],
}

_memory_store: dict[str, str] = {}  # used only when keyring is unavailable (and in tests)


def _keyring():
    if os.getenv("MDR_DISABLE_KEYRING") == "1":
        return None
    try:
        import keyring

        return keyring
    except Exception:  # pragma: no cover
        return None


def get_secret(name: str, env_vars: list[str] | None = None) -> tuple[str, str]:
    """Return (secret, source) where source is 'credential_store', 'env', 'memory' or ''."""
    kr = _keyring()
    if kr:
        try:
            v = kr.get_password(SERVICE, name)
            if v:
                return v, "credential_store"
        except Exception as exc:  # pragma: no cover
            log.warning("Credential store read failed: %s", exc)
    if name in _memory_store:
        return _memory_store[name], "memory"
    for env in env_vars or ENV_KEYS.get(name, []):
        v = os.getenv(env)
        if v:
            return v, "env"
    return "", ""


def set_secret(name: str, value: str) -> str:
    value = value.strip()
    kr = _keyring()
    if kr:
        try:
            kr.set_password(SERVICE, name, value)
            _memory_store.pop(name, None)
            return "credential_store"
        except Exception as exc:  # pragma: no cover
            log.warning("Credential store write failed, using session memory: %s", exc)
    _memory_store[name] = value
    return "memory"


def delete_secret(name: str) -> None:
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(SERVICE, name)
        except Exception:
            pass
    _memory_store.pop(name, None)


def get_api_key(provider: str) -> tuple[str, str]:
    return get_secret(f"{provider}_api_key", ENV_KEYS.get(provider, []))


def set_api_key(provider: str, key: str) -> str:
    return set_secret(f"{provider}_api_key", key)


def delete_api_key(provider: str) -> None:
    delete_secret(f"{provider}_api_key")


def mask(key: str) -> str:
    if not key:
        return ""
    return f"••••{key[-4:]}" if len(key) > 8 else "••••"

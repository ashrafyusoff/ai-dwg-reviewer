"""API credential storage.

Keys are stored in the operating system credential store (Windows Credential
Manager via ``keyring``). Environment variables (``.env``) are supported for
development and take effect when no stored key exists. Keys are never returned
to the frontend; only a masked hint is exposed.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

SERVICE = "AI-Mechanical-Drawing-Reviewer"

ENV_KEYS = {
    "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "deepseek": ["DEEPSEEK_API_KEY"],
    "azure": ["AZURE_OPENAI_API_KEY", "AZURE_AI_API_KEY"],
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


def get_api_key(provider: str) -> tuple[str, str]:
    """Return (key, source) where source is 'credential_store', 'env', 'memory' or ''."""
    kr = _keyring()
    if kr:
        try:
            v = kr.get_password(SERVICE, f"{provider}_api_key")
            if v:
                return v, "credential_store"
        except Exception as exc:  # pragma: no cover
            log.warning("Credential store read failed: %s", exc)
    if provider in _memory_store:
        return _memory_store[provider], "memory"
    for env in ENV_KEYS.get(provider, []):
        v = os.getenv(env)
        if v:
            return v, "env"
    return "", ""


def set_api_key(provider: str, key: str) -> str:
    key = key.strip()
    kr = _keyring()
    if kr:
        try:
            kr.set_password(SERVICE, f"{provider}_api_key", key)
            _memory_store.pop(provider, None)
            return "credential_store"
        except Exception as exc:  # pragma: no cover
            log.warning("Credential store write failed, using session memory: %s", exc)
    _memory_store[provider] = key
    return "memory"


def delete_api_key(provider: str) -> None:
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(SERVICE, f"{provider}_api_key")
        except Exception:
            pass
    _memory_store.pop(provider, None)


def mask(key: str) -> str:
    if not key:
        return ""
    return f"••••{key[-4:]}" if len(key) > 8 else "••••"

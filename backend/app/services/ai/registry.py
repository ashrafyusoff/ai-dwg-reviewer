"""Provider registry: builds adapters from stored configuration."""
from __future__ import annotations

import os

import httpx
from sqlalchemy.orm import Session

from ... import models
from .. import credentials, settings_service
from .azure import AzureProvider
from .base import AIProvider, ProviderError, ProviderSettings
from .deepseek import DeepSeekProvider
from .gemini import GeminiProvider

PROVIDERS: dict[str, type[AIProvider]] = {
    "gemini": GeminiProvider,
    "deepseek": DeepSeekProvider,
    "azure": AzureProvider,
}

PROVIDER_INFO = {
    "gemini": {
        "display_name": "Gemini Agent",
        "vendor": "Google",
        "description": "Google Gemini API (Generative Language API). Multimodal: analyses rendered drawing images directly.",
        "key_url": "https://aistudio.google.com/apikey",
        "suggested_models": ["gemini-2.5-pro", "gemini-2.5-flash"],
        "fields": ["api_key", "model"],
    },
    "deepseek": {
        "display_name": "DeepSeek Agent",
        "vendor": "DeepSeek",
        "description": "DeepSeek API (OpenAI-compatible). Public chat models are text-only, so locally extracted drawing text and features are analysed.",
        "key_url": "https://platform.deepseek.com/api_keys",
        "suggested_models": ["deepseek-chat", "deepseek-reasoner"],
        "fields": ["api_key", "model", "supports_vision"],
    },
    "azure": {
        "display_name": "Azure AI Agent",
        "vendor": "Microsoft",
        "description": "Azure OpenAI / Azure AI Foundry model deployment. Requires your own deployed model endpoint (not Microsoft 365 Copilot).",
        "key_url": "https://ai.azure.com/",
        "suggested_models": [],
        "fields": ["endpoint", "api_key", "model", "api_style", "api_version", "supports_vision"],
    },
}

DEFAULTS = {
    "gemini": {"model": "gemini-2.5-pro", "supports_vision": True},
    "deepseek": {"model": "deepseek-chat", "supports_vision": False},
    "azure": {"model": "", "api_style": "azure_openai", "api_version": "2024-10-21", "supports_vision": True},
}

# Optional injectable transport (tests)
TEST_TRANSPORT: httpx.BaseTransport | None = None


def ensure_agent_rows(db: Session) -> None:
    for name, d in DEFAULTS.items():
        row = db.get(models.AgentConfig, name)
        if row is None:
            row = models.AgentConfig(
                provider=name,
                enabled=False,
                model=d.get("model", ""),
                api_style=d.get("api_style", ""),
                api_version=d.get("api_version", ""),
                supports_vision=d.get("supports_vision", False),
                endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", "") if name == "azure" else "",
                extra={},
            )
            db.add(row)
    db.commit()


def build_provider(db: Session, name: str) -> AIProvider:
    if name not in PROVIDERS:
        raise ProviderError("config", f"Unknown AI provider '{name}'.")
    row = db.get(models.AgentConfig, name)
    if row is None:
        ensure_agent_rows(db)
        row = db.get(models.AgentConfig, name)
    key, _src = credentials.get_api_key(name)
    ai = settings_service.get_setting(db, "ai_processing")
    s = ProviderSettings(
        provider=name,
        api_key=key,
        model=row.model,
        endpoint=row.endpoint,
        api_version=row.api_version,
        api_style=row.api_style,
        supports_vision=row.supports_vision if name != "gemini" else True,
        timeout_s=float(ai.get("timeout_s", 180)),
        temperature=float(ai.get("temperature", 0.1)),
        max_output_tokens=int(ai.get("max_output_tokens", 8192)),
        extra=row.extra or {},
    )
    return PROVIDERS[name](s, transport=TEST_TRANSPORT)

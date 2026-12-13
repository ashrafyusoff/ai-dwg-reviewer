"""Microsoft Azure AI adapter (Azure OpenAI / Azure AI Foundry deployments).

Supported API styles:
- ``azure_openai``  : {endpoint}/openai/deployments/{deployment}/chat/completions?api-version=...
- ``openai_v1``     : {endpoint}/openai/v1/chat/completions  (model = deployment name)
- ``foundry_models``: {endpoint}/models/chat/completions?api-version=... (Azure AI model inference)

This requires an actual model deployment in your Azure subscription. Microsoft
365 Copilot / Copilot Chat / GitHub Copilot do not provide this API.
"""
from __future__ import annotations

from .base import AIProvider, Capabilities, Part, ProviderError, ProviderResponse, TextPart
from .openai_compat import build_messages, chat_completion

DEFAULT_API_VERSION = "2024-10-21"
DEFAULT_FOUNDRY_API_VERSION = "2024-05-01-preview"


class AzureProvider(AIProvider):
    name = "azure"
    display_name = "Azure AI Agent"
    default_model = ""

    def _style(self) -> str:
        return self.settings.api_style or "azure_openai"

    def _headers(self) -> dict:
        return {"api-key": self.settings.api_key, "Content-Type": "application/json"}

    def _target(self) -> tuple[str, dict | None, bool]:
        """Return (url, params, include_model_in_body)."""
        ep = (self.settings.endpoint or "").rstrip("/")
        if not ep.startswith("https://") and not ep.startswith("http://"):
            raise ProviderError("config", "Azure AI Agent: endpoint URL must start with https:// (e.g. https://<resource>.openai.azure.com).")
        dep = self.settings.model
        style = self._style()
        if style == "openai_v1":
            return f"{ep}/openai/v1/chat/completions", None, True
        if style == "foundry_models":
            return f"{ep}/models/chat/completions", {"api-version": self.settings.api_version or DEFAULT_FOUNDRY_API_VERSION}, True
        return f"{ep}/openai/deployments/{dep}/chat/completions", {"api-version": self.settings.api_version or DEFAULT_API_VERSION}, False

    def capabilities(self) -> Capabilities:
        vision = bool(self.settings.supports_vision)
        notes = ["Capabilities depend on the deployed model; set 'vision capable' only for deployments that accept images (e.g. GPT-4o / GPT-4.1 family)."]
        if not vision:
            notes.append("Vision disabled: drawing images are NOT sent; local text extraction is used.")
        return Capabilities(vision=vision, native_pdf=False, json_mode=True, max_images=12 if vision else 0, notes=notes)

    def require_key(self) -> None:
        if not self.settings.endpoint:
            raise ProviderError("config", "Azure AI Agent: no endpoint configured.")
        if not self.settings.api_key:
            raise ProviderError("config", "Azure AI Agent: no API key configured.")
        if not self.settings.model:
            raise ProviderError("config", "Azure AI Agent: no deployment/model name configured.")

    def test_connection(self) -> dict:
        # Azure has no universal list endpoint for deployments with key auth, so
        # a minimal completion (a few tokens, no drawing data) verifies the deployment.
        self.require_key()
        url, params, with_model = self._target()
        body: dict = {
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
            "max_tokens": 5,
        }
        if with_model:
            body["model"] = self.settings.model
        resp = chat_completion(self, url, self._headers(), body, params)
        return {"ok": True, "message": f"Connected to deployment '{self.settings.model}' (model reported: {resp.model}).", "models": []}

    def generate(self, system: str, parts: list[Part], json_output: bool = True) -> ProviderResponse:
        self.require_key()
        url, params, with_model = self._target()
        messages, _ = build_messages(system, parts, self.capabilities().vision)
        body: dict = {
            "messages": messages,
            "max_tokens": self.settings.max_output_tokens,
            "temperature": self.settings.temperature,
        }
        if json_output:
            body["response_format"] = {"type": "json_object"}
        if with_model:
            body["model"] = self.settings.model
        return chat_completion(self, url, self._headers(), body, params)


__all__ = ["AzureProvider", "TextPart"]

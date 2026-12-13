"""DeepSeek adapter (OpenAI-compatible Chat Completions API).

DeepSeek's public chat models (deepseek-chat, deepseek-reasoner) accept text
only. Drawing content is therefore provided as locally extracted vector/OCR
text and structured features. Images are only sent if the user explicitly
marks the configured model as vision-capable.
"""
from __future__ import annotations

from .base import AIProvider, Capabilities, Part, ProviderError, ProviderResponse
from .openai_compat import build_messages, chat_completion

DEFAULT_BASE = "https://api.deepseek.com"


class DeepSeekProvider(AIProvider):
    name = "deepseek"
    display_name = "DeepSeek Agent"
    default_model = "deepseek-chat"

    @property
    def base(self) -> str:
        return (self.settings.endpoint or DEFAULT_BASE).rstrip("/")

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.settings.api_key}", "Content-Type": "application/json"}

    def _is_reasoner(self) -> bool:
        return "reasoner" in (self.settings.model or "").lower()

    def capabilities(self) -> Capabilities:
        vision = bool(self.settings.supports_vision)
        notes = []
        if not vision:
            notes.append("Text-only model: drawing images are NOT sent. Analysis uses locally extracted PDF text, OCR and features.")
        if self._is_reasoner():
            notes.append("Reasoner model: JSON mode/temperature are not used; output JSON is parsed from the answer.")
        return Capabilities(vision=vision, native_pdf=False, json_mode=not self._is_reasoner(), max_images=8 if vision else 0, notes=notes)

    def list_models(self) -> list[str]:
        if not self.settings.api_key:
            raise ProviderError("config", "DeepSeek Agent: no API key configured.")
        data = self._get(f"{self.base}/models", headers=self._headers())
        return sorted(m.get("id", "") for m in data.get("data", []) if m.get("id"))

    def test_connection(self) -> dict:
        models = self.list_models()
        model = self.settings.model
        if model and models and model not in models:
            return {"ok": False, "message": f"API key valid, but model '{model}' is not listed.", "models": models}
        return {"ok": True, "message": f"Connected. Models: {', '.join(models) or 'n/a'}", "models": models}

    def generate(self, system: str, parts: list[Part], json_output: bool = True) -> ProviderResponse:
        self.require_key()
        messages, _dropped = build_messages(system, parts, self.capabilities().vision)
        body: dict = {
            "model": self.settings.model,
            "messages": messages,
            "max_tokens": self.settings.max_output_tokens,
            "stream": False,
        }
        if not self._is_reasoner():
            body["temperature"] = self.settings.temperature
            if json_output:
                body["response_format"] = {"type": "json_object"}
        return chat_completion(self, f"{self.base}/chat/completions", self._headers(), body)

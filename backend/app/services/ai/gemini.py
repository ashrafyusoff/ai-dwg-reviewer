"""Google Gemini adapter (Generative Language REST API).

Gemini models are natively multimodal: rendered drawing images (and optionally
the original PDF) are sent as inline data. JSON output is requested with
``responseMimeType: application/json``.
"""
from __future__ import annotations

import base64

from .base import AIProvider, Capabilities, ImagePart, Part, PdfPart, ProviderError, ProviderResponse, TextPart

DEFAULT_BASE = "https://generativelanguage.googleapis.com/v1beta"
INLINE_LIMIT_BYTES = 18 * 1024 * 1024  # inline request payload limit (~20 MB)


class GeminiProvider(AIProvider):
    name = "gemini"
    display_name = "Gemini Agent"
    default_model = "gemini-2.5-pro"

    @property
    def base(self) -> str:
        return (self.settings.endpoint or DEFAULT_BASE).rstrip("/")

    def _headers(self) -> dict:
        return {"x-goog-api-key": self.settings.api_key, "Content-Type": "application/json"}

    def capabilities(self) -> Capabilities:
        return Capabilities(
            vision=True,
            native_pdf=True,
            json_mode=True,
            max_images=24,
            notes=["Multimodal: drawing page images and tiles are analysed directly."],
        )

    def list_models(self) -> list[str]:
        if not self.settings.api_key:
            raise ProviderError("config", "Gemini Agent: no API key configured.")
        data = self._get(f"{self.base}/models", headers=self._headers(), params={"pageSize": 200})
        names = []
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                names.append(m.get("name", "").removeprefix("models/"))
        return sorted(n for n in names if n)

    def test_connection(self) -> dict:
        models = self.list_models()
        model = self.settings.model
        if model and model not in models:
            return {
                "ok": False,
                "message": f"API key valid, but model '{model}' is not available for this key.",
                "models": models,
            }
        return {"ok": True, "message": f"Connected. {len(models)} models available.", "models": models}

    def generate(self, system: str, parts: list[Part], json_output: bool = True) -> ProviderResponse:
        self.require_key()
        g_parts: list[dict] = []
        total = 0
        for p in parts:
            if isinstance(p, TextPart):
                g_parts.append({"text": p.text})
            elif isinstance(p, ImagePart):
                total += len(p.png)
                g_parts.append({"text": f"[Image: {p.label}]"})
                g_parts.append({"inlineData": {"mimeType": p.mime, "data": base64.b64encode(p.png).decode()}})
            elif isinstance(p, PdfPart):
                if len(p.data) > INLINE_LIMIT_BYTES:
                    continue  # too large for inline PDF; images already provide content
                total += len(p.data)
                g_parts.append({"text": f"[Original PDF: {p.label}]"})
                g_parts.append({"inlineData": {"mimeType": "application/pdf", "data": base64.b64encode(p.data).decode()}})
        if total * 1.37 > INLINE_LIMIT_BYTES:
            raise ProviderError(
                "capability",
                "Gemini Agent: drawing images exceed the inline request size limit. Reduce AI render DPI or max pages in Application Settings.",
            )
        gen_cfg: dict = {"temperature": self.settings.temperature, "maxOutputTokens": self.settings.max_output_tokens}
        if json_output:
            gen_cfg["responseMimeType"] = "application/json"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": g_parts}],
            "generationConfig": gen_cfg,
        }
        data = self._post(f"{self.base}/models/{self.settings.model}:generateContent", headers=self._headers(), json_body=body)
        fb = data.get("promptFeedback", {})
        if fb.get("blockReason"):
            raise ProviderError("blocked", f"Gemini Agent: request blocked ({fb['blockReason']}).")
        cands = data.get("candidates") or []
        if not cands:
            raise ProviderError("invalid_response", "Gemini Agent: no candidates returned.")
        cand = cands[0]
        text = "".join(pt.get("text", "") for pt in cand.get("content", {}).get("parts", []) if not pt.get("thought"))
        finish = cand.get("finishReason", "")
        if finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
            raise ProviderError("blocked", f"Gemini Agent: response blocked ({finish}).")
        if finish == "MAX_TOKENS" and not text.strip().endswith("}"):
            raise ProviderError("invalid_response", "Gemini Agent: response truncated (max output tokens reached). Increase max output tokens in settings.")
        usage = data.get("usageMetadata", {})
        return ProviderResponse(
            text=text,
            model=data.get("modelVersion", self.settings.model),
            usage={
                "input_tokens": usage.get("promptTokenCount"),
                "output_tokens": usage.get("candidatesTokenCount"),
                "total_tokens": usage.get("totalTokenCount"),
            },
            finish_reason=finish,
            latency_s=round(getattr(self, "_last_latency", 0.0), 2),
        )

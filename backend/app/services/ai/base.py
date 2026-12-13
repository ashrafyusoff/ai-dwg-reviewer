"""Common AI provider interface.

All providers (Gemini, DeepSeek, Azure AI) implement :class:`AIProvider` and are
used by the same drawing review engine. Provider-specific request formats,
image handling and capability limitations are implemented in the adapters.
"""
from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx


class ProviderError(Exception):
    """Raised for any provider failure. Never triggers silent provider fallback."""

    def __init__(self, kind: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.kind = kind  # config | auth | timeout | unavailable | rate_limit | invalid_response | capability | http | blocked
        self.message = message
        self.status_code = status_code

    def to_dict(self) -> dict:
        return {"kind": self.kind, "message": self.message, "status_code": self.status_code}


@dataclass
class TextPart:
    text: str


@dataclass
class ImagePart:
    png: bytes
    label: str
    mime: str = "image/png"


@dataclass
class PdfPart:
    data: bytes
    label: str


Part = TextPart | ImagePart | PdfPart


@dataclass
class Capabilities:
    vision: bool
    native_pdf: bool
    json_mode: bool
    max_images: int = 16
    notes: list[str] = field(default_factory=list)


@dataclass
class ProviderResponse:
    text: str
    model: str
    usage: dict = field(default_factory=dict)
    finish_reason: str = ""
    latency_s: float = 0.0


@dataclass
class ProviderSettings:
    provider: str
    api_key: str = ""
    model: str = ""
    endpoint: str = ""
    api_version: str = ""
    api_style: str = ""
    supports_vision: bool = False
    timeout_s: float = 180.0
    temperature: float = 0.1
    max_output_tokens: int = 8192
    extra: dict = field(default_factory=dict)


class AIProvider(ABC):
    name: str = ""
    display_name: str = ""
    default_model: str = ""

    def __init__(self, settings: ProviderSettings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self._transport = transport  # injectable for tests

    # ------------------------------------------------------------------ helpers
    def client(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(timeout or self.settings.timeout_s, connect=20.0),
            transport=self._transport,
        )

    def _post(self, url: str, *, headers: dict, json_body: dict, params: dict | None = None, timeout: float | None = None) -> dict:
        t0 = time.perf_counter()
        try:
            with self.client(timeout) as c:
                resp = c.post(url, headers=headers, json=json_body, params=params)
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", f"{self.display_name}: request timed out ({exc.__class__.__name__}).") from exc
        except httpx.ConnectError as exc:
            raise ProviderError("unavailable", f"{self.display_name}: cannot connect to {url.split('?')[0]} ({exc}).") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("unavailable", f"{self.display_name}: network error: {exc}") from exc
        self._last_latency = time.perf_counter() - t0
        return self._handle(resp)

    def _get(self, url: str, *, headers: dict, params: dict | None = None, timeout: float = 30.0) -> dict:
        try:
            with self.client(timeout) as c:
                resp = c.get(url, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", f"{self.display_name}: request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("unavailable", f"{self.display_name}: cannot connect: {exc}") from exc
        return self._handle(resp)

    def _handle(self, resp: httpx.Response) -> dict:
        if resp.status_code >= 400:
            detail = _error_detail(resp)
            code = resp.status_code
            if code in (401, 403):
                raise ProviderError("auth", f"{self.display_name}: authentication failed (HTTP {code}). {detail}", code)
            if code == 404:
                raise ProviderError("config", f"{self.display_name}: endpoint, model or deployment not found (HTTP 404). {detail}", code)
            if code == 429:
                raise ProviderError("rate_limit", f"{self.display_name}: rate limit or quota exceeded (HTTP 429). {detail}", code)
            if code == 402:
                raise ProviderError("auth", f"{self.display_name}: insufficient balance / payment required (HTTP 402). {detail}", code)
            if code >= 500:
                raise ProviderError("unavailable", f"{self.display_name}: provider unavailable (HTTP {code}). {detail}", code)
            raise ProviderError("http", f"{self.display_name}: request rejected (HTTP {code}). {detail}", code)
        try:
            return resp.json()
        except ValueError as exc:
            raise ProviderError("invalid_response", f"{self.display_name}: response was not valid JSON.") from exc

    def require_key(self) -> None:
        if not self.settings.api_key:
            raise ProviderError("config", f"{self.display_name}: no API key configured. Add it in AI Agent Settings.")
        if not self.settings.model:
            raise ProviderError("config", f"{self.display_name}: no model selected.")

    # ------------------------------------------------------------------ interface
    @abstractmethod
    def capabilities(self) -> Capabilities: ...

    @abstractmethod
    def test_connection(self) -> dict:
        """Return {ok, message, models?}. Must not send drawing data."""

    @abstractmethod
    def generate(self, system: str, parts: list[Part], json_output: bool = True) -> ProviderResponse: ...

    def list_models(self) -> list[str]:
        return []

    def info(self) -> dict:
        caps = self.capabilities()
        return {
            "provider": self.name,
            "display_name": self.display_name,
            "model": self.settings.model,
            "capabilities": {
                "vision": caps.vision,
                "native_pdf": caps.native_pdf,
                "json_mode": caps.json_mode,
                "max_images": caps.max_images,
                "notes": caps.notes,
            },
        }


def _error_detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300]
    if isinstance(data, dict):
        err = data.get("error", data)
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code") or json.dumps(err)[:300]
            return str(msg)[:500]
        return str(err)[:500]
    return str(data)[:300]


def parse_json_text(text: str) -> dict[str, Any]:
    """Robustly parse a JSON object from model output (strips fences / prose)."""
    if not text or not text.strip():
        raise ProviderError("invalid_response", "The AI returned an empty response.")
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.DOTALL)
    if fence:
        t = fence.group(1).strip()
    try:
        obj = json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError("invalid_response", "The AI response did not contain a JSON object.")
        try:
            obj = json.loads(t[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ProviderError("invalid_response", f"The AI response contained malformed JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ProviderError("invalid_response", "The AI response JSON was not an object.")
    return obj

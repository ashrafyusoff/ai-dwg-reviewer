"""Tests for Gemini, DeepSeek, and Azure AI adapters + error handling."""
from __future__ import annotations

import json

import httpx
import pytest

from app.services.ai.azure import AzureProvider
from app.services.ai.base import ImagePart, ProviderError, ProviderSettings, TextPart, parse_json_text
from app.services.ai.deepseek import DeepSeekProvider
from app.services.ai.gemini import GeminiProvider


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_gemini_connection_and_multimodal_generate():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and "/models" in str(req.url):
            return httpx.Response(
                200,
                json={"models": [{"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]}]},
            )
        seen["body"] = json.loads(req.content.decode())
        seen["key"] = req.headers.get("x-goog-api-key")
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-pro",
                "candidates": [{"content": {"parts": [{"text": '{"summary":"ok","findings":[]}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 120},
            },
        )

    p = GeminiProvider(ProviderSettings(provider="gemini", api_key="test-key", model="gemini-2.5-pro"), transport=_mock_transport(handler))
    res = p.test_connection()
    assert res["ok"] is True
    assert "gemini-2.5-pro" in res["models"]

    out = p.generate("system", [TextPart("hello"), ImagePart(b"\x89PNG\r\n", "Page 1")], json_output=True)
    assert seen["key"] == "test-key"
    # Verify inlineData image was included
    parts = seen["body"]["contents"][0]["parts"]
    assert any("inlineData" in pt for pt in parts)
    assert parse_json_text(out.text)["summary"] == "ok"


def test_deepseek_text_only_respects_capability_and_reasoner():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]})
        seen["body"] = json.loads(req.content.decode())
        return httpx.Response(
            200,
            json={"model": "deepseek-chat", "choices": [{"message": {"content": '{"summary":"ds ok","findings":[]}'}, "finish_reason": "stop"}], "usage": {"total_tokens": 50}},
        )

    p = DeepSeekProvider(ProviderSettings(provider="deepseek", api_key="ds-key", model="deepseek-chat", supports_vision=False), transport=_mock_transport(handler))
    assert p.capabilities().vision is False
    assert p.test_connection()["ok"] is True

    p.generate("sys", [TextPart("extracted text"), ImagePart(b"png", "Page 1")])
    # Must send string content (no image_url) because supports_vision is False
    assert isinstance(seen["body"]["messages"][1]["content"], str)


def test_azure_all_three_api_styles_and_connection_test():
    urls = []

    def handler(req: httpx.Request) -> httpx.Response:
        urls.append(str(req.url))
        return httpx.Response(
            200,
            json={"model": "gpt-4o", "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]},
        )

    for style, expected_fragment in [
        ("azure_openai", "/openai/deployments/my-dep/chat/completions"),
        ("openai_v1", "/openai/v1/chat/completions"),
        ("foundry_models", "/models/chat/completions"),
    ]:
        p = AzureProvider(
            ProviderSettings(
                provider="azure",
                endpoint="https://my-res.openai.azure.com",
                api_key="az-key",
                model="my-dep",
                api_style=style,
                supports_vision=True,
            ),
            transport=_mock_transport(handler),
        )
        res = p.test_connection()
        assert res["ok"] is True
        assert expected_fragment in urls[-1]


def test_provider_error_handling_auth_timeout_unavailable_invalid_json():
    # Invalid credentials (401)
    p_auth = GeminiProvider(
        ProviderSettings(provider="gemini", api_key="bad", model="gemini-2.5-pro"),
        transport=_mock_transport(lambda _r: httpx.Response(401, json={"error": {"message": "API key invalid"}})),
    )
    with pytest.raises(ProviderError) as exc:
        p_auth.test_connection()
    assert exc.value.kind == "auth"

    # Timeout
    def raise_timeout(_r):
        raise httpx.ReadTimeout("timed out")

    p_to = DeepSeekProvider(ProviderSettings(provider="deepseek", api_key="k", model="deepseek-chat"), transport=_mock_transport(raise_timeout))
    with pytest.raises(ProviderError) as exc:
        p_to.generate("sys", [TextPart("hi")])
    assert exc.value.kind == "timeout"

    # Provider unavailable (503)
    p_503 = AzureProvider(
        ProviderSettings(provider="azure", endpoint="https://x.openai.azure.com", api_key="k", model="dep"),
        transport=_mock_transport(lambda _r: httpx.Response(503, json={"error": {"message": "Service unavailable"}})),
    )
    with pytest.raises(ProviderError) as exc:
        p_503.test_connection()
    assert exc.value.kind == "unavailable"

    # Malformed / empty AI response
    with pytest.raises(ProviderError) as exc:
        parse_json_text("This is not JSON at all")
    assert exc.value.kind == "invalid_response"
    with pytest.raises(ProviderError) as exc:
        parse_json_text("")
    assert exc.value.kind == "invalid_response"

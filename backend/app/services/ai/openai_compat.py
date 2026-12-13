"""Shared helpers for OpenAI-compatible chat completion APIs (DeepSeek, Azure)."""
from __future__ import annotations

import base64

from .base import AIProvider, ImagePart, Part, PdfPart, ProviderError, ProviderResponse, TextPart


def build_messages(system: str, parts: list[Part], vision: bool) -> tuple[list[dict], int]:
    """Build chat messages. Images are only included if the model supports vision.

    Returns (messages, images_dropped).
    """
    dropped = 0
    if vision:
        content: list[dict] = []
        for p in parts:
            if isinstance(p, TextPart):
                content.append({"type": "text", "text": p.text})
            elif isinstance(p, ImagePart):
                content.append({"type": "text", "text": f"[Image: {p.label}]"})
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{p.mime};base64,{base64.b64encode(p.png).decode()}", "detail": "high"},
                    }
                )
            elif isinstance(p, PdfPart):
                dropped += 1
        user: dict = {"role": "user", "content": content}
    else:
        texts = []
        for p in parts:
            if isinstance(p, TextPart):
                texts.append(p.text)
            else:
                dropped += 1
        user = {"role": "user", "content": "\n\n".join(texts)}
    return [{"role": "system", "content": system}, user], dropped


def chat_completion(
    provider: AIProvider,
    url: str,
    headers: dict,
    body: dict,
    params: dict | None = None,
) -> ProviderResponse:
    """POST a chat completion with compatibility retries for newer model families.

    Some models reject ``temperature``/``max_tokens``/``response_format``; the
    request is retried once with the incompatible parameter adjusted.
    """
    attempts = 0
    while True:
        attempts += 1
        try:
            data = provider._post(url, headers=headers, json_body=body, params=params)
            break
        except ProviderError as exc:
            msg = exc.message.lower()
            if exc.kind != "http" or attempts > 3:
                raise
            if "max_tokens" in msg and "max_completion_tokens" in msg and "max_tokens" in body:
                body = dict(body)
                body["max_completion_tokens"] = body.pop("max_tokens")
                continue
            if "temperature" in msg and "temperature" in body:
                body = dict(body)
                body.pop("temperature")
                continue
            if "response_format" in msg and "response_format" in body:
                body = dict(body)
                body.pop("response_format")
                continue
            raise
    choices = data.get("choices") or []
    if not choices:
        raise ProviderError("invalid_response", f"{provider.display_name}: no choices returned.")
    choice = choices[0]
    msg = choice.get("message") or {}
    text = msg.get("content") or ""
    if isinstance(text, list):  # some APIs return content parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    finish = choice.get("finish_reason") or ""
    if finish == "content_filter":
        raise ProviderError("blocked", f"{provider.display_name}: response blocked by content filter.")
    if finish == "length" and not text.strip().endswith("}"):
        raise ProviderError("invalid_response", f"{provider.display_name}: response truncated (max tokens reached).")
    usage = data.get("usage") or {}
    return ProviderResponse(
        text=text,
        model=data.get("model") or body.get("model") or provider.settings.model,
        usage={
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
        },
        finish_reason=finish,
        latency_s=round(getattr(provider, "_last_latency", 0.0), 2),
    )

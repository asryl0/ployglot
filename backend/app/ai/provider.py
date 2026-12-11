"""Provider-independent AI service interface (Gemini, OpenAI, and Grounded Deterministic fallback)."""

from __future__ import annotations

import json
from typing import Any, Optional

import httpx

from app.config import settings
from app.logging_config import audit_log


def is_external_ai_configured() -> bool:
    if settings.codepilot_ai_provider == "deterministic":
        return False
    return bool(settings.gemini_api_key or settings.openai_api_key)


def active_ai_provider_name() -> str:
    pref = settings.codepilot_ai_provider
    if pref == "deterministic":
        return "deterministic-evidence-analyzer"
    if pref == "gemini" and settings.gemini_api_key:
        return f"gemini:{settings.gemini_model}"
    if pref == "openai" and settings.openai_api_key:
        return f"openai:{settings.openai_model}"
    if settings.gemini_api_key:
        return f"gemini:{settings.gemini_model}"
    if settings.openai_api_key:
        return f"openai:{settings.openai_model}"
    return "deterministic-evidence-analyzer"


async def call_llm_json(system_prompt: str, user_prompt: str) -> tuple[Optional[dict[str, Any]], str, Optional[str]]:
    """Call configured external LLM and parse strict JSON. Returns (data, provider_name, error_msg)."""
    provider = active_ai_provider_name()
    if provider == "deterministic-evidence-analyzer":
        return None, provider, None

    try:
        if provider.startswith("gemini:") and settings.gemini_api_key:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
            )
            payload = {
                "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                body = resp.json()
                text = body["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text), provider, None

        if provider.startswith("openai:") and settings.openai_api_key:
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"}
            payload = {
                "model": settings.openai_model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                text = body["choices"][0]["message"]["content"]
                return json.loads(text), provider, None

    except Exception as exc:
        audit_log("ai_provider_error", provider=provider, error=str(exc))
        return None, "deterministic-evidence-analyzer", f"External AI provider '{provider}' failed ({exc}); fell back to deterministic analyzer."

    return None, "deterministic-evidence-analyzer", None

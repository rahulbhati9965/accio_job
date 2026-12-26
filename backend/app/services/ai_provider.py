from __future__ import annotations

import json
import logging
import re
from typing import Any
import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


class LLMProvider:
    """
    Provider-agnostic async LLM client supporting Gemini, Groq, OpenRouter,
    and graceful fallback when no API key is configured.
    Reuses keep-alive HTTP connections to avoid per-call TLS handshakes.
    """

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10)
            )
        return self._client

    def is_configured(self) -> bool:
        s = get_settings()
        provider = s.llm_provider.lower()
        if provider == "gemini" and s.gemini_api_key:
            return True
        if provider == "groq" and s.groq_api_key:
            return True
        if provider == "openrouter" and s.openrouter_api_key:
            return True
        return False

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
        timeout: float = 5.0,
    ) -> dict[str, Any] | None:
        s = get_settings()
        provider = s.llm_provider.lower()
        try:
            if provider == "gemini" and s.gemini_api_key:
                raw = await self._call_gemini(
                    api_key=s.gemini_api_key,
                    model=s.gemini_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    timeout=timeout,
                )
            elif provider == "groq" and s.groq_api_key:
                raw = await self._call_openai_compat(
                    url="https://api.groq.com/openai/v1/chat/completions",
                    api_key=s.groq_api_key,
                    model=s.groq_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    timeout=timeout,
                )
            elif provider == "openrouter" and s.openrouter_api_key:
                raw = await self._call_openai_compat(
                    url="https://openrouter.ai/api/v1/chat/completions",
                    api_key=s.openrouter_api_key,
                    model=s.openrouter_model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    timeout=timeout,
                )
            else:
                return None
            return _extract_json_block(raw) if raw else None
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            logger.warning("LLM call failed (%s): %s status=%s", provider, type(exc).__name__, status)
            return None

    async def _call_gemini(
        self,
        *,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        timeout: float,
    ) -> str | None:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen_config: dict[str, Any] = {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "maxOutputTokens": 512,
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        client = self._get_client()
        resp = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=payload,
            timeout=httpx.Timeout(timeout, connect=min(timeout, 2.0)),
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

    async def _call_openai_compat(
        self,
        *,
        url: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        timeout: float,
    ) -> str | None:
        payload = {
            "model": model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": 256,
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return None
            return str(choices[0].get("message", {}).get("content", "")).strip()


llm_provider = LLMProvider()

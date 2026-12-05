"""Google Gemini REST provider with header-based auth and native JSON response mode."""

from __future__ import annotations

from typing import Sequence

import httpx

from john_wick.core.providers import LLMProvider, ProviderError
from john_wick.core.schemas import AssistantTurnOutput, parse_assistant_output

_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self._api_key = api_key
        self._client = client

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

    def generate_structured(
        self,
        *,
        messages: Sequence[dict[str, str]],
        system_prompt: str,
        model: str,
        timeout_s: float = 20.0,
    ) -> AssistantTurnOutput:
        clean_model = model.removeprefix("models/")
        url = f"{_GEMINI_BASE_URL}/models/{clean_model}:generateContent"

        contents = []
        for msg in messages:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": msg.get("content", "")}]})

        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }

        try:
            if self._client is not None:
                resp = self._client.post(url, json=payload, headers=self._headers(), timeout=timeout_s)
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.post(url, json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini transport error: {exc}", retryable=True) from exc

        if resp.status_code in (429, 500, 502, 503, 504):
            raise ProviderError(
                f"Gemini transient error HTTP {resp.status_code}",
                status_code=resp.status_code,
                retryable=True,
            )
        if resp.status_code >= 400:
            raise ProviderError(
                f"Gemini API error HTTP {resp.status_code}",
                status_code=resp.status_code,
                retryable=False,
            )

        try:
            body = resp.json()
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            return parse_assistant_output(text)
        except Exception as exc:
            raise ProviderError(f"Gemini invalid structured response: {exc}", retryable=True) from exc

    def list_models(self, timeout_s: float = 10.0) -> list[str]:
        url = f"{_GEMINI_BASE_URL}/models"
        try:
            if self._client is not None:
                resp = self._client.get(url, headers=self._headers(), timeout=timeout_s)
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
            models: list[str] = []
            for item in data.get("models", []):
                methods = item.get("supportedGenerationMethods", [])
                if "generateContent" in methods:
                    name = str(item.get("name", "")).removeprefix("models/")
                    if name:
                        models.append(name)
            return sorted(models)
        except Exception as exc:
            raise ProviderError(f"Failed to list Gemini models: {exc}", retryable=False) from exc

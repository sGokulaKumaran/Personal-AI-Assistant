"""Universal OpenAI-compatible provider (OpenRouter, Ollama, custom endpoints)."""

from __future__ import annotations

from typing import Sequence

import httpx

from john_wick.core.providers import LLMProvider, ProviderError
from john_wick.core.schemas import AssistantTurnOutput, parse_assistant_output


class OpenAICompatProvider(LLMProvider):
    name = "openai_compat"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        provider_name: str = "openrouter",
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.name = provider_name
        self._client = client

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if "openrouter.ai" in self._base_url:
            headers["HTTP-Referer"] = "https://localhost.john-wick-desktop"
            headers["X-Title"] = "John Wick Continental Assistant"
        return headers

    def generate_structured(
        self,
        *,
        messages: Sequence[dict[str, str]],
        system_prompt: str,
        model: str,
        timeout_s: float = 20.0,
    ) -> AssistantTurnOutput:
        url = f"{self._base_url}/chat/completions"
        full_messages = [{"role": "system", "content": system_prompt}, *messages]
        payload = {
            "model": model,
            "messages": full_messages,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }

        try:
            if self._client is not None:
                resp = self._client.post(url, json=payload, headers=self._headers(), timeout=timeout_s)
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.post(url, json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} transport error: {exc}", retryable=True) from exc

        if resp.status_code in (429, 500, 502, 503, 504):
            raise ProviderError(
                f"{self.name} transient error HTTP {resp.status_code}",
                status_code=resp.status_code,
                retryable=True,
            )
        if resp.status_code >= 400:
            raise ProviderError(
                f"{self.name} API error HTTP {resp.status_code}",
                status_code=resp.status_code,
                retryable=False,
            )

        try:
            body = resp.json()
            text = body["choices"][0]["message"]["content"]
            return parse_assistant_output(text)
        except Exception as exc:
            raise ProviderError(f"{self.name} invalid structured response: {exc}", retryable=True) from exc

    def list_models(self, timeout_s: float = 10.0) -> list[str]:
        url = f"{self._base_url}/models"
        try:
            if self._client is not None:
                resp = self._client.get(url, headers=self._headers(), timeout=timeout_s)
            else:
                with httpx.Client(timeout=timeout_s) as client:
                    resp = client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
            ids = [str(item["id"]) for item in data.get("data", []) if item.get("id")]
            return sorted(ids)
        except Exception as exc:
            raise ProviderError(f"Failed to list models from {self.name}: {exc}", retryable=False) from exc

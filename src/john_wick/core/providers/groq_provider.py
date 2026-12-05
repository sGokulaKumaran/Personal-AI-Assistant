"""Groq ultra-low-latency provider built atop OpenAI-compatible JSON endpoint."""

from __future__ import annotations

import httpx

from john_wick.core.providers.openai_compat import OpenAICompatProvider


class GroqProvider(OpenAICompatProvider):
    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        super().__init__(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            provider_name="groq",
            client=client,
        )

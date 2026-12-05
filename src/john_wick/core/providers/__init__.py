"""Provider abstraction & HTTP exceptions for the 3-tier model router."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

from john_wick.core.schemas import AssistantTurnOutput


class ProviderError(Exception):
    """Raised when an LLM API call fails or returns invalid structured output."""

    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = True) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class LLMProvider(ABC):
    """Unified interface for Gemini, Groq, and OpenAI-compatible providers."""

    name: str

    @abstractmethod
    def generate_structured(
        self,
        *,
        messages: Sequence[dict[str, str]],
        system_prompt: str,
        model: str,
        timeout_s: float = 20.0,
    ) -> AssistantTurnOutput:
        """Send messages and return a strictly validated AssistantTurnOutput."""

    @abstractmethod
    def list_models(self, timeout_s: float = 10.0) -> list[str]:
        """Discover models available for the configured API key."""

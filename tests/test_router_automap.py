"""Tests for Router Validate & Auto-Map, 404 invalidation, and zero cross-provider leakage."""

from __future__ import annotations

from john_wick.config import ModelSlotConfig
from john_wick.core.providers import LLMProvider, ProviderError
from john_wick.core.router import ModelRouter
from john_wick.core.schemas import AssistantTurnOutput


def test_router_automap_and_no_cross_provider_fallback(isolated_env) -> None:
    vault = isolated_env["vault"]
    vault.set_secret("groq", "gsk_TestGroqKey1234567890")
    settings = isolated_env["settings"]

    # Deliberately configure an outdated/bad Groq model name
    settings.router.reflex = ModelSlotConfig(provider="groq", model="bad-404-model")
    settings.router.balanced = ModelSlotConfig(provider="groq", model="qwen/qwen3-32b")
    settings.router.high_table = ModelSlotConfig(provider="groq", model="openai/gpt-oss-120b")

    called_models: list[tuple[str, str]] = []
    traces: list[dict] = []

    class _MockGroq(LLMProvider):
        name = "groq"

        def generate_structured(self, *, messages, system_prompt, model, timeout_s=20.0):
            called_models.append((self.name, model))
            if model == "bad-404-model":
                raise ProviderError("HTTP 404 model not found", status_code=404, retryable=True)
            return AssistantTurnOutput(spoken_reply="Groq valid response.")

        def list_models(self, timeout_s=10.0):
            return ["openai/gpt-oss-20b", "qwen/qwen3-32b", "openai/gpt-oss-120b"]

    router = ModelRouter(
        vault,
        lambda: settings,
        provider_factory=lambda name, _k, _u: _MockGroq(),
        trace_cb=traces.append,
    )

    # Validate & Auto-Map picks valid Groq models per tier and clears invalid list
    res_map = router.validate_and_automap("groq")
    assert res_map["mapped"]["reflex"] == "openai/gpt-oss-20b"
    assert res_map["mapped"]["high_table"] == "openai/gpt-oss-120b"
    assert settings.router.reflex.model == "openai/gpt-oss-20b"

    # Now test 404 tracking & zero Gemini model sent to Groq
    settings.router.reflex = ModelSlotConfig(provider="groq", model="bad-404-model")
    turn = router.route_turn(
        utterance="hey",
        messages=[{"role": "user", "content": "hey"}],
        system_prompt="test",
    )
    assert turn.output.spoken_reply == "Groq valid response."
    assert "bad-404-model" in settings.invalid_models.get("groq", [])
    assert all("gemini" not in m for (_p, m) in called_models)
    assert any(t.get("status") == "invalid" for t in traces)

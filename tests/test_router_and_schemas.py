"""Tests for 3-tier ComplexityClassifier, strict Pydantic schemas, and router failover."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from john_wick.core.classifier import ComplexityClassifier, RouteTier
from john_wick.core.providers import LLMProvider, ProviderError
from john_wick.core.router import ModelRouter
from john_wick.core.schemas import AssistantTurnOutput, parse_assistant_output


def test_complexity_classifier_3_tiers_and_voice_cues() -> None:
    assert ComplexityClassifier.classify("hey hermes") == RouteTier.REFLEX
    assert ComplexityClassifier.classify("hey john") == RouteTier.REFLEX
    assert ComplexityClassifier.classify("open downloads") == RouteTier.REFLEX
    assert ComplexityClassifier.classify("set a reminder in 1 hour to check build") == RouteTier.REFLEX

    assert (
        ComplexityClassifier.classify("remind me when to leave to get home by 8 pm with 40m drive")
        == RouteTier.BALANCED
    )
    assert ComplexityClassifier.classify("open youtube") == RouteTier.BALANCED

    assert (
        ComplexityClassifier.classify(
            "search the web and tell me the best mechanical keyboards for coding under 150 dollars"
        )
        == RouteTier.HIGH_TABLE
    )
    # Voice override cues
    assert ComplexityClassifier.classify("quick summarize quantum computing") == RouteTier.REFLEX
    assert ComplexityClassifier.classify("deep check my day schedule") == RouteTier.HIGH_TABLE


def test_dynamic_wake_phrase_and_preferences_defaults() -> None:
    from john_wick.audio.wake_word import matches_wake_phrase
    from john_wick.config import AppSettings

    s = AppSettings()
    assert s.preferences.assistant_name == "Hermes"
    assert s.preferences.hud_accent == "cyan"
    assert matches_wake_phrase("Hey Hermes, open downloads") == "hey hermes"
    assert matches_wake_phrase("Hey Jarvis, check battery", assistant_name="Jarvis") == "hey jarvis"
    assert matches_wake_phrase("Jarvis check battery", hair_trigger=True, assistant_name="Jarvis") == "jarvis"


def test_strict_schema_rejects_extra_or_unknown_tools() -> None:
    good_json = (
        '```json\n'
        '{"spoken_reply":"Opening Downloads.","ui_card":"launch_card",'
        '"orb_animation":"tactical_sweep","display_markdown":"ok","quick_actions":[],'
        '"tool_call":{"tool_name":"open_whitelisted_target","alias_or_name":"downloads","target_type":"folder"}}\n'
        '```'
    )
    parsed = parse_assistant_output(good_json)
    assert parsed.tool_call is not None
    assert parsed.tool_call.tool_name == "open_whitelisted_target"

    # Extra hallucinated field must fail strict Pydantic extra="forbid"
    with pytest.raises(ValidationError):
        parse_assistant_output(
            '{"spoken_reply":"ok","hallucinated_shell":"rm -rf /"}'
        )

    # Unknown tool_name must fail discriminated union
    with pytest.raises(ValidationError):
        parse_assistant_output(
            '{"spoken_reply":"ok","tool_call":{"tool_name":"exec_powershell","cmd":"whoami"}}'
        )


def test_router_failover_across_providers_on_rate_limit(isolated_env) -> None:
    vault = isolated_env["vault"]
    vault.set_secret("gemini", "AIzaFakeGemini1234567890")
    vault.set_secret("groq", "gsk_FakeGroq1234567890")
    settings = isolated_env["settings"]

    calls: list[tuple[str, str]] = []

    class _FakeProvider(LLMProvider):
        def __init__(self, prov_name: str) -> None:
            self.name = prov_name

        def generate_structured(self, *, messages, system_prompt, model, timeout_s=20.0):
            calls.append((self.name, model))
            if self.name == "gemini":
                raise ProviderError("HTTP 429 rate limited", status_code=429, retryable=True)
            return AssistantTurnOutput(spoken_reply="Failover succeeded via Groq.")

        def list_models(self, timeout_s=10.0):
            return []

    router = ModelRouter(
        vault,
        lambda: settings,
        provider_factory=lambda name, _k, _u: _FakeProvider(name),
    )

    res = router.route_turn(
        utterance="hey",
        messages=[{"role": "user", "content": "hey"}],
        system_prompt="test",
    )
    assert res.used_fallback is True
    assert res.provider == "groq"
    assert res.output.spoken_reply == "Failover succeeded via Groq."
    assert ("gemini", settings.router.reflex.model) in calls


def test_router_offline_deterministic_fallback_with_zero_keys(isolated_env) -> None:
    vault = isolated_env["vault"]
    settings = isolated_env["settings"]
    router = ModelRouter(vault, lambda: settings)

    res = router.route_turn(
        utterance="remind me in 15 minutes to stretch",
        messages=[{"role": "user", "content": "remind me in 15 minutes to stretch"}],
        system_prompt="test",
        whitelist_aliases=["safe_docs"],
        loadout_names=["Test Loadout"],
    )
    assert res.provider == "local_reflex"
    assert res.output.tool_call is not None
    assert res.output.tool_call.tool_name == "schedule_reminder"
    assert res.output.tool_call.duration_seconds == 900

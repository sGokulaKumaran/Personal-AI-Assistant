"""3-Tier Dynamic Model Router with automatic failover & offline local fallback."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Callable, Sequence

from john_wick.config import AppSettings, ModelSlotConfig
from john_wick.core.classifier import ComplexityClassifier, RouteTier
from john_wick.core.providers import LLMProvider, ProviderError
from john_wick.core.providers.gemini_provider import GeminiProvider
from john_wick.core.providers.groq_provider import GroqProvider
from john_wick.core.providers.openai_compat import OpenAICompatProvider
from john_wick.core.schemas import (
    ActivateTacticalLoadoutTool,
    AssistantTurnOutput,
    InspectSystemOrClipboardTool,
    OpenWhitelistedTargetTool,
    OrbAnimationPreset,
    ScheduleReminderTool,
    UICardType,
    WebBrowseOrSearchTool,
)
from john_wick.security.vault import EncryptedVault

log = logging.getLogger("john_wick.router")


@dataclass(frozen=True)
class RouteResult:
    output: AssistantTurnOutput
    tier: RouteTier
    provider: str
    model: str
    latency_ms: int
    used_fallback: bool = False
    fallback_notes: str = ""


_DEFAULT_MODEL_BY_PROVIDER = {
    "gemini": {
        RouteTier.REFLEX: "gemini-2.5-flash-lite",
        RouteTier.BALANCED: "gemini-2.5-flash",
        RouteTier.HIGH_TABLE: "gemini-2.5-pro",
    },
    "groq": {
        RouteTier.REFLEX: "llama-3.1-8b-instant",
        RouteTier.BALANCED: "llama-3.3-70b-versatile",
        RouteTier.HIGH_TABLE: "llama-3.3-70b-versatile",
    },
    "openrouter": {
        RouteTier.REFLEX: "google/gemini-2.5-flash-lite",
        RouteTier.BALANCED: "google/gemini-2.5-flash",
        RouteTier.HIGH_TABLE: "google/gemini-2.5-pro",
    },
    "openai_compat": {
        RouteTier.REFLEX: "gpt-4o-mini",
        RouteTier.BALANCED: "gpt-4o-mini",
        RouteTier.HIGH_TABLE: "gpt-4o",
    },
}


class ModelRouter:
    """Routes user turns to Reflex / Balanced / High-Table models with automatic failover."""

    def __init__(
        self,
        vault: EncryptedVault,
        settings_supplier: Callable[[], AppSettings],
        provider_factory: Callable[[str, str, str], LLMProvider] | None = None,
    ) -> None:
        self._vault = vault
        self._get_settings = settings_supplier
        self._provider_factory = provider_factory

    def _build_provider(self, provider_name: str, api_key: str, base_url: str) -> LLMProvider:
        if self._provider_factory is not None:
            return self._provider_factory(provider_name, api_key, base_url)
        norm = provider_name.lower()
        if norm == "gemini":
            return GeminiProvider(api_key)
        if norm == "groq":
            return GroqProvider(api_key)
        if norm == "openrouter":
            return OpenAICompatProvider(api_key, base_url="https://openrouter.ai/api/v1", provider_name="openrouter")
        if norm == "openai_compat":
            return OpenAICompatProvider(api_key, base_url=base_url or "http://localhost:11434/v1", provider_name="openai_compat")
        raise ProviderError(f"Unknown provider '{provider_name}'", retryable=False)

    def _slot_for_tier(self, settings: AppSettings, tier: RouteTier) -> ModelSlotConfig:
        if tier == RouteTier.REFLEX:
            return settings.router.reflex
        if tier == RouteTier.BALANCED:
            return settings.router.balanced
        return settings.router.high_table

    def _candidate_chain(self, settings: AppSettings, primary_tier: RouteTier) -> list[tuple[RouteTier, str, str]]:
        """Build ordered list of (tier, provider, model) candidates with configured secrets."""
        chain: list[tuple[RouteTier, str, str]] = []
        seen: set[tuple[str, str]] = set()

        tier_order = {
            RouteTier.REFLEX: [RouteTier.REFLEX, RouteTier.BALANCED, RouteTier.HIGH_TABLE],
            RouteTier.BALANCED: [RouteTier.BALANCED, RouteTier.HIGH_TABLE, RouteTier.REFLEX],
            RouteTier.HIGH_TABLE: [RouteTier.HIGH_TABLE, RouteTier.BALANCED, RouteTier.REFLEX],
        }[primary_tier]

        for t in tier_order:
            slot = self._slot_for_tier(settings, t)
            if self._vault.has_secret(slot.provider) or slot.provider == "openai_compat":
                # For openai_compat allow local Ollama without key only if base_url is localhost
                if slot.provider == "openai_compat" and not self._vault.has_secret("openai_compat"):
                    if "localhost" not in settings.router.custom_openai_base_url and "127.0.0.1" not in settings.router.custom_openai_base_url:
                        continue
                key = (slot.provider, slot.model)
                if key not in seen:
                    seen.add(key)
                    chain.append((t, slot.provider, slot.model))

        # Add any other configured providers as secondary failovers
        for prov in ("gemini", "groq", "openrouter"):
            if self._vault.has_secret(prov):
                fallback_model = _DEFAULT_MODEL_BY_PROVIDER[prov][primary_tier]
                if (prov, fallback_model) not in seen:
                    seen.add((prov, fallback_model))
                    chain.append((primary_tier, prov, fallback_model))

        return chain

    def route_turn(
        self,
        *,
        utterance: str,
        messages: Sequence[dict[str, str]],
        system_prompt: str,
        has_followup_context: bool = False,
        whitelist_aliases: Sequence[str] = (),
        loadout_names: Sequence[str] = (),
    ) -> RouteResult:
        settings = self._get_settings()
        target_tier = ComplexityClassifier.classify(utterance, has_followup_context=has_followup_context)
        candidates = self._candidate_chain(settings, target_tier)

        errors: list[str] = []
        for idx, (cand_tier, provider_name, model_name) in enumerate(candidates):
            api_key = self._vault.get_secret(provider_name) or ""
            started = time.perf_counter()
            try:
                provider = self._build_provider(
                    provider_name, api_key, settings.router.custom_openai_base_url
                )
                output = provider.generate_structured(
                    messages=messages,
                    system_prompt=system_prompt,
                    model=model_name,
                )
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                return RouteResult(
                    output=output,
                    tier=cand_tier,
                    provider=provider_name,
                    model=model_name,
                    latency_ms=elapsed_ms,
                    used_fallback=idx > 0,
                    fallback_notes="; ".join(errors),
                )
            except ProviderError as exc:
                errors.append(f"{provider_name}/{model_name}: {exc}")
                log.warning("Provider attempt failed (%s/%s): %s", provider_name, model_name, exc)
                continue

        # Deterministic offline fallback so core local actions still work with 0 keys or offline
        started = time.perf_counter()
        offline_out = self._deterministic_offline_fallback(
            utterance, whitelist_aliases=whitelist_aliases, loadout_names=loadout_names
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        note = "; ".join(errors) if errors else "No cloud API keys configured in Encrypted Vault."
        return RouteResult(
            output=offline_out,
            tier=target_tier,
            provider="local_reflex",
            model="offline-deterministic",
            latency_ms=elapsed_ms,
            used_fallback=True,
            fallback_notes=note,
        )

    def discover_models(self, provider_name: str) -> list[str]:
        settings = self._get_settings()
        api_key = self._vault.get_secret(provider_name) or ""
        if not api_key and not (
            provider_name == "openai_compat"
            and (
                "localhost" in settings.router.custom_openai_base_url
                or "127.0.0.1" in settings.router.custom_openai_base_url
            )
        ):
            raise ProviderError(f"No API key stored in Vault for '{provider_name}'.", retryable=False)
        provider = self._build_provider(
            provider_name, api_key, settings.router.custom_openai_base_url
        )
        return provider.list_models()

    @staticmethod
    def _deterministic_offline_fallback(
        utterance: str,
        *,
        whitelist_aliases: Sequence[str],
        loadout_names: Sequence[str],
    ) -> AssistantTurnOutput:
        text = (utterance or "").strip()
        lower = text.lower()

        if re.match(r"^(hey|hi|hello|yo)(\s+(john|wick|john wick))?[!.\s]*$", lower):
            return AssistantTurnOutput(
                spoken_reply="At your service. What do you need?",
                ui_card=UICardType.MINIMAL_SPEECH,
                orb_animation=OrbAnimationPreset.GOLD_PULSE_CALM,
                display_markdown="Standing by in Continental Sentinel mode.",
                quick_actions=["Open Downloads", "Check system battery", "Set a 10m timer"],
            )

        # Offline reminder parsing: "remind me in 1 hour to X"
        rem_match = re.search(
            r"(?:remind me|set (?:a )?(?:timer|reminder))\s+in\s+(\d+)\s*(s|sec|seconds?|m|min|minutes?|h|hr|hours?)(?:\s+(?:to|for)\s+(.+))?",
            lower,
        )
        if rem_match:
            val = int(rem_match.group(1))
            unit = rem_match.group(2)
            mult = 3600 if unit.startswith("h") else (60 if unit.startswith("m") else 1)
            msg = (rem_match.group(3) or "Scheduled timer").strip().capitalize()
            return AssistantTurnOutput(
                spoken_reply=f"Reminder set for {val} {unit}: {msg}.",
                ui_card=UICardType.COUNTDOWN_CARD,
                orb_animation=OrbAnimationPreset.CHRONO_ARC,
                display_markdown=f"**Timer Armed:** {msg}",
                tool_call=ScheduleReminderTool(
                    tool_name="schedule_reminder",
                    message=msg,
                    duration_seconds=val * mult,
                ),
            )

        # Offline telemetry check
        if any(k in lower for k in ("battery", "cpu", "ram", "memory", "telemetry", "system health")):
            return AssistantTurnOutput(
                spoken_reply="Pulling live system telemetry.",
                ui_card=UICardType.TELEMETRY_CARD,
                orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
                tool_call=InspectSystemOrClipboardTool(
                    tool_name="inspect_system_or_clipboard", target="system_telemetry"
                ),
            )

        # Offline loadout activation
        for loadout in loadout_names:
            if loadout.lower() in lower:
                return AssistantTurnOutput(
                    spoken_reply=f"Activating {loadout}.",
                    ui_card=UICardType.LOADOUT_CARD,
                    orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
                    tool_call=ActivateTacticalLoadoutTool(
                        tool_name="activate_tactical_loadout", loadout_name=loadout
                    ),
                )

        # Offline whitelisted open
        open_match = re.match(r"^(?:open|launch|start)\s+(?:the\s+)?(.+?)(?:\s+folder|\s+app|\s+software)?$", lower)
        if open_match:
            target = open_match.group(1).strip()
            for alias in whitelist_aliases:
                if alias.lower() in target or target in alias.lower():
                    return AssistantTurnOutput(
                        spoken_reply=f"Opening {alias}.",
                        ui_card=UICardType.LAUNCH_CARD,
                        orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
                        tool_call=OpenWhitelistedTargetTool(
                            tool_name="open_whitelisted_target", alias_or_name=alias, target_type="auto"
                        ),
                    )

        # Offline web search launch
        if any(k in lower for k in ("search", "google", "youtube", "browse")):
            query = re.sub(r"^(?:search|google|youtube|browse)\s+(?:for\s+)?", "", text, flags=re.IGNORECASE).strip()
            site = "youtube" if "youtube" in lower else ("github" if "github" in lower else None)
            return AssistantTurnOutput(
                spoken_reply="Searching the web now.",
                ui_card=UICardType.WEB_INTEL_CARD,
                orb_animation=OrbAnimationPreset.RADAR_SCAN,
                tool_call=WebBrowseOrSearchTool(
                    tool_name="web_browse_or_search",
                    mode="deep_research" if "tell me" in lower or "best" in lower else "open_browser",
                    query=query or text,
                    site_hint=site,
                ),
            )

        return AssistantTurnOutput(
            spoken_reply="Configure an API key in Settings under Encrypted Vault to unlock full conversational intelligence.",
            ui_card=UICardType.DEEP_ANSWER_CARD,
            orb_animation=OrbAnimationPreset.GOLD_PULSE_CALM,
            display_markdown=(
                "**Offline Local Reflex Active**\n\n"
                "No cloud API key is configured in `data/vault.enc` yet (or the provider is unreachable). "
                "Open **Settings → Encrypted Vault & Router** to add your Gemini, Groq, or OpenRouter key."
            ),
            quick_actions=["Open Downloads", "Check battery", "Set a 5 minute timer"],
        )

"""3-Tier Dynamic Model Router with Validate & Auto-Map, same-provider failover, and neural traces."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence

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


# Per-provider ordered preferences for Validate & Auto-Map (never cross-provider!)
_AUTOMAP_PREFERENCES: dict[str, dict[RouteTier, list[str]]] = {
    "gemini": {
        RouteTier.REFLEX: ["gemini-2.5-flash-lite", "gemini-2.0-flash-lite", "gemini-2.5-flash"],
        RouteTier.BALANCED: ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-pro"],
        RouteTier.HIGH_TABLE: ["gemini-2.5-pro", "gemini-2.5-flash"],
    },
    "groq": {
        RouteTier.REFLEX: [
            "openai/gpt-oss-20b",
            "llama-3.1-8b-instant",
            "llama3-8b-8192",
            "gemma2-9b-it",
        ],
        RouteTier.BALANCED: [
            "llama-3.3-70b-versatile",
            "qwen/qwen3-32b",
            "openai/gpt-oss-20b",
        ],
        RouteTier.HIGH_TABLE: [
            "openai/gpt-oss-120b",
            "llama-3.3-70b-versatile",
            "qwen/qwen3-32b",
        ],
    },
    "openrouter": {
        RouteTier.REFLEX: ["google/gemini-2.5-flash-lite", "openai/gpt-4o-mini"],
        RouteTier.BALANCED: ["google/gemini-2.5-flash", "anthropic/claude-3.5-haiku", "openai/gpt-4o-mini"],
        RouteTier.HIGH_TABLE: ["google/gemini-2.5-pro", "anthropic/claude-sonnet-4", "openai/gpt-4o"],
    },
    "openai_compat": {
        RouteTier.REFLEX: ["gpt-4o-mini", "llama3.2", "qwen2.5:7b"],
        RouteTier.BALANCED: ["gpt-4o-mini", "gpt-4o", "qwen2.5:14b"],
        RouteTier.HIGH_TABLE: ["gpt-4o", "o3-mini", "qwen2.5:32b"],
    },
}


class ModelRouter:
    """Routes user turns across Reflex / Balanced / High-Table with strict provider isolation."""

    def __init__(
        self,
        vault: EncryptedVault,
        settings_supplier: Callable[[], AppSettings],
        provider_factory: Callable[[str, str, str], LLMProvider] | None = None,
        settings_saver: Callable[[AppSettings], None] | None = None,
        trace_cb: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._vault = vault
        self._get_settings = settings_supplier
        self._save_settings = settings_saver
        self._provider_factory = provider_factory
        self._trace_cb = trace_cb

    def set_trace_callback(self, cb: Callable[[dict[str, Any]], None] | None) -> None:
        self._trace_cb = cb

    def _emit_trace(self, **payload: Any) -> None:
        if self._trace_cb is not None:
            try:
                self._trace_cb(payload)
            except Exception:
                pass

    def _build_provider(self, provider_name: str, api_key: str, base_url: str) -> LLMProvider:
        if self._provider_factory is not None:
            return self._provider_factory(provider_name, api_key, base_url)
        norm = provider_name.lower()
        if norm == "gemini":
            return GeminiProvider(api_key)
        if norm == "groq":
            return GroqProvider(api_key)
        if norm == "openrouter":
            return OpenAICompatProvider(
                api_key, base_url="https://openrouter.ai/api/v1", provider_name="openrouter"
            )
        if norm == "openai_compat":
            return OpenAICompatProvider(
                api_key,
                base_url=base_url or "http://localhost:11434/v1",
                provider_name="openai_compat",
            )
        raise ProviderError(f"Unknown provider '{provider_name}'", retryable=False)

    @staticmethod
    def _slot_for_tier(settings: AppSettings, tier: RouteTier) -> ModelSlotConfig:
        if tier == RouteTier.REFLEX:
            return settings.router.reflex
        if tier == RouteTier.BALANCED:
            return settings.router.balanced
        return settings.router.high_table

    def _is_provider_usable(self, settings: AppSettings, provider_name: str) -> bool:
        if self._vault.has_secret(provider_name):
            return True
        if provider_name == "openai_compat":
            url = settings.router.custom_openai_base_url
            return "localhost" in url or "127.0.0.1" in url
        return False

    def _candidate_chain(
        self, settings: AppSettings, primary_tier: RouteTier
    ) -> list[tuple[RouteTier, str, str]]:
        """Build ordered (tier, provider, model) candidates without cross-provider model pollution."""
        chain: list[tuple[RouteTier, str, str]] = []
        seen: set[tuple[str, str]] = set()

        tier_order = {
            RouteTier.REFLEX: [RouteTier.REFLEX, RouteTier.BALANCED, RouteTier.HIGH_TABLE],
            RouteTier.BALANCED: [RouteTier.BALANCED, RouteTier.HIGH_TABLE, RouteTier.REFLEX],
            RouteTier.HIGH_TABLE: [RouteTier.HIGH_TABLE, RouteTier.BALANCED, RouteTier.REFLEX],
        }[primary_tier]

        # 1. User-configured slots in tier order (skip models already flagged invalid)
        for t in tier_order:
            slot = self._slot_for_tier(settings, t)
            if not self._is_provider_usable(settings, slot.provider):
                continue
            bad = set(settings.invalid_models.get(slot.provider, []))
            if slot.model in bad:
                continue
            key = (slot.provider, slot.model)
            if key not in seen:
                seen.add(key)
                chain.append((t, slot.provider, slot.model))

        # 2. Secondary failover strictly from validated models belonging to each usable provider
        for prov in ("gemini", "groq", "openrouter", "openai_compat"):
            if not self._is_provider_usable(settings, prov):
                continue
            validated = settings.validated_models.get(prov, [])
            bad = set(settings.invalid_models.get(prov, []))
            prefs = _AUTOMAP_PREFERENCES.get(prov, {}).get(primary_tier, [])

            chosen: str | None = None
            if validated:
                v_set = set(validated) - bad
                for p in prefs:
                    if p in v_set:
                        chosen = p
                        break
                if chosen is None and v_set:
                    chosen = sorted(v_set)[0]
            else:
                for p in prefs:
                    if p not in bad:
                        chosen = p
                        break

            if chosen and (prov, chosen) not in seen:
                seen.add((prov, chosen))
                chain.append((primary_tier, prov, chosen))

        return chain

    def validate_and_automap(
        self,
        provider_name: str,
        *,
        apply_slots: bool = True,
    ) -> dict[str, Any]:
        """Fetch /models from provider, cache valid list, clear 404s, and auto-map tiers."""
        settings = self._get_settings()
        models = self.discover_models(provider_name)
        settings.validated_models[provider_name] = list(models)
        settings.invalid_models[provider_name] = []

        mapped: dict[str, str] = {}
        if models:
            m_set = set(models)
            prefs_map = _AUTOMAP_PREFERENCES.get(provider_name, {})
            for tier in (RouteTier.REFLEX, RouteTier.BALANCED, RouteTier.HIGH_TABLE):
                chosen = None
                for cand in prefs_map.get(tier, []):
                    if cand in m_set:
                        chosen = cand
                        break
                if chosen is None:
                    # Heuristic fallback within THIS provider's own validated list
                    if tier == RouteTier.REFLEX:
                        chosen = next((m for m in models if any(k in m.lower() for k in ("lite", "8b", "20b", "mini", "instant"))), models[0])
                    elif tier == RouteTier.HIGH_TABLE:
                        chosen = next((m for m in models if any(k in m.lower() for k in ("pro", "120b", "70b", "sonnet", "opus", "4o"))), models[-1])
                    else:
                        chosen = next((m for m in models if any(k in m.lower() for k in ("flash", "70b", "32b", "qwen", "27b"))), models[0])
                mapped[tier.value] = chosen

            if apply_slots:
                settings.router.reflex = ModelSlotConfig(provider=provider_name, model=mapped["reflex"])
                settings.router.balanced = ModelSlotConfig(provider=provider_name, model=mapped["balanced"])
                settings.router.high_table = ModelSlotConfig(provider=provider_name, model=mapped["high_table"])

        if self._save_settings is not None:
            self._save_settings(settings)

        self._emit_trace(
            tier="automap",
            provider=provider_name,
            model=",".join(mapped.values()),
            phase="validated",
            status="ok",
            latency_ms=0,
        )
        return {"provider": provider_name, "models": models, "mapped": mapped}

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
        target_tier = ComplexityClassifier.classify(
            utterance, has_followup_context=has_followup_context
        )
        candidates = self._candidate_chain(settings, target_tier)

        errors: list[str] = []
        for idx, (cand_tier, provider_name, model_name) in enumerate(candidates):
            api_key = self._vault.get_secret(provider_name) or ""
            started = time.perf_counter()
            self._emit_trace(
                tier=cand_tier.value,
                provider=provider_name,
                model=model_name,
                phase="trying",
                status="pending",
                latency_ms=0,
            )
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
                self._emit_trace(
                    tier=cand_tier.value,
                    provider=provider_name,
                    model=model_name,
                    phase="completed",
                    status="ok",
                    latency_ms=elapsed_ms,
                )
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
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                errors.append(f"{provider_name}/{model_name}: {exc}")
                is_404 = exc.status_code == 404
                if is_404:
                    bad_list = settings.invalid_models.setdefault(provider_name, [])
                    if model_name not in bad_list:
                        bad_list.append(model_name)
                    if self._save_settings is not None:
                        self._save_settings(settings)
                self._emit_trace(
                    tier=cand_tier.value,
                    provider=provider_name,
                    model=model_name,
                    phase="failed",
                    status="invalid" if is_404 else "failover",
                    latency_ms=elapsed_ms,
                    error=str(exc),
                )
                log.warning("Provider attempt failed (%s/%s): %s", provider_name, model_name, exc)
                continue

        # Deterministic offline fallback so core local actions still work with 0 keys or offline
        started = time.perf_counter()
        offline_out = self._deterministic_offline_fallback(
            utterance, whitelist_aliases=whitelist_aliases, loadout_names=loadout_names
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        note = "; ".join(errors) if errors else "No cloud API keys configured in Encrypted Vault."
        self._emit_trace(
            tier=target_tier.value,
            provider="local_reflex",
            model="offline-deterministic",
            phase="completed",
            status="failover",
            latency_ms=elapsed_ms,
        )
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
            raise ProviderError(
                f"No API key stored in Vault for '{provider_name}'.", retryable=False
            )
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

        if re.match(r"^(hey|hi|hello|yo)(\s+(hermes|john|wick|john wick))?[!.\s]*$", lower):
            return AssistantTurnOutput(
                spoken_reply="At your service, sir. Hermes is standing by.",
                ui_card=UICardType.MINIMAL_SPEECH,
                orb_animation=OrbAnimationPreset.GOLD_PULSE_CALM,
                display_markdown="Standing by in Sentinel mode.",
                quick_actions=["Open Downloads", "Check system battery", "Set a 10m timer"],
            )

        rem_match = re.search(
            r"(?:remind me|set (?:a )?(?:timer|reminder))\s+in\s+(\d+)\s*(seconds?|sec|s|minutes?|min|m|hours?|hr|h)\b(?:\s+(?:to|for)\s+(.+))?",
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

        if any(k in lower for k in ("battery", "cpu", "ram", "memory", "telemetry", "system health")):
            return AssistantTurnOutput(
                spoken_reply="Pulling live system telemetry.",
                ui_card=UICardType.TELEMETRY_CARD,
                orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
                tool_call=InspectSystemOrClipboardTool(
                    tool_name="inspect_system_or_clipboard", target="system_telemetry"
                ),
            )

        for loadout in loadout_names:
            if loadout.lower() in lower:
                return AssistantTurnOutput(
                    spoken_reply=f"Deploying {loadout}.",
                    ui_card=UICardType.LOADOUT_CARD,
                    orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
                    tool_call=ActivateTacticalLoadoutTool(
                        tool_name="activate_tactical_loadout", loadout_name=loadout
                    ),
                )

        open_match = re.match(
            r"^(?:open|launch|start)\s+(?:the\s+)?(.+?)(?:\s+folder|\s+app|\s+software)?$", lower
        )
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

        if any(k in lower for k in ("search", "google", "youtube", "browse")):
            query = re.sub(
                r"^(?:search|google|youtube|browse)\s+(?:for\s+)?", "", text, flags=re.IGNORECASE
            ).strip()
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
            spoken_reply="Open Stark Workshop to configure or validate your API models.",
            ui_card=UICardType.DEEP_ANSWER_CARD,
            orb_animation=OrbAnimationPreset.GOLD_PULSE_CALM,
            display_markdown=(
                "**Offline Local Reflex Active**\n\n"
                "No valid cloud model responded. Open **Stark Workshop → Vault & Router** and click **Validate & Auto-Map**."
            ),
            quick_actions=["Open Downloads", "Check battery", "Set a 5 minute timer"],
        )

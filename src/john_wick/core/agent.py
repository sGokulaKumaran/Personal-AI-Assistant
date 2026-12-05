"""Agentic Orchestrator coordinating Router, SecurityPolicyGate, OS Execution, and Audit Ledger."""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from john_wick.config import AppSettings
from john_wick.core.classifier import RouteTier
from john_wick.core.router import ModelRouter, RouteResult
from john_wick.core.schemas import (
    ActivateTacticalLoadoutTool,
    AssistantTurnOutput,
    InspectSystemOrClipboardTool,
    ManageRemindersTool,
    OpenWhitelistedTargetTool,
    OrbAnimationPreset,
    RequestTrashItemTool,
    RequestUnlistedPathOpenTool,
    ScheduleReminderTool,
    UICardType,
    WebBrowseOrSearchTool,
)
from john_wick.security.policy_gate import (
    ConfirmationReceipt,
    GateDecision,
    PolicyEvaluation,
    SecurityPolicyGate,
)
from john_wick.storage.audit_ledger import AuditLedger
from john_wick.storage.reminder_store import ReminderRecord, ReminderStore

log = logging.getLogger("john_wick.agent")


@dataclass
class TurnExecutionResult:
    spoken_reply: str
    ui_card: UICardType
    orb_animation: OrbAnimationPreset
    display_markdown: str
    quick_actions: list[str]
    tier: RouteTier
    provider: str
    model: str
    latency_ms: int
    gate_decision: str
    outcome: str
    card_payload: dict[str, Any] = field(default_factory=dict)


ConfirmationCallback = Callable[[PolicyEvaluation, str], ConfirmationReceipt | None]


class JohnWickAgent:
    """High-level coordinator uniting LLM routing, hard policy gates, and tool execution."""

    def __init__(
        self,
        *,
        router: ModelRouter,
        policy_gate: SecurityPolicyGate,
        reminder_store: ReminderStore,
        audit_ledger: AuditLedger,
        whitelist_manager: Any,
        app_launcher: Any,
        web_engine: Any,
        loadout_runner: Any,
        system_tools: Any,
        settings_supplier: Callable[[], AppSettings],
        vault: Any,
        confirmation_handler: ConfirmationCallback | None = None,
    ) -> None:
        self._router = router
        self._gate = policy_gate
        self._reminders = reminder_store
        self._audit = audit_ledger
        self._whitelist = whitelist_manager
        self._launcher = app_launcher
        self._web = web_engine
        self._loadouts = loadout_runner
        self._system_tools = system_tools
        self._get_settings = settings_supplier
        self._vault = vault
        self._confirm_cb = confirmation_handler
        self._history: deque[dict[str, str]] = deque(maxlen=8)
        self._last_turn_ts: float = 0.0

    def set_confirmation_handler(self, handler: ConfirmationCallback) -> None:
        self._confirm_cb = handler

    def _build_system_prompt(self) -> str:
        aliases = self._whitelist.list_all_aliases()
        loadouts = self._loadouts.list_names()
        prefs = self._get_settings().preferences
        assistant_name = (prefs.assistant_name or "Hermes").strip()
        callsign = (prefs.user_callsign or "Sir").strip()
        style_hint = {
            "concise": "Ultra-brief, direct 1-sentence answers.",
            "detailed": "Thorough, informative answers in display_markdown with a crisp spoken_reply.",
            "tactical": "Calm, ultra-concise, precision JARVIS-style tactical tone.",
        }.get(prefs.response_style, "Calm, ultra-concise, precision JARVIS-style tactical tone.")
        now_local = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M (%Z)")
        return (
            f"You are {assistant_name}, a personal Windows desktop AI assistant addressing the user as '{callsign}'.\n"
            f"Style: {style_hint}\n"
            f"Current local time: {now_local}.\n"
            f"Whitelisted apps & folders: {', '.join(aliases) or 'none'}.\n"
            f"Available Tactical Loadouts: {', '.join(loadouts) or 'none'}.\n"
            "Respond ONLY with a single JSON object matching this exact schema:\n"
            "{\n"
            '  "spoken_reply": "1-2 concise sentences max (<=320 chars)",\n'
            '  "ui_card": "minimal_speech|launch_card|countdown_card|web_intel_card|telemetry_card|loadout_card|deep_answer_card|crimson_security_gate",\n'
            '  "orb_animation": "gold_pulse_calm|tactical_sweep|chrono_arc|radar_scan|deep_synthesis|crimson_alert",\n'
            '  "display_markdown": "optional concise markdown details for the HUD card",\n'
            '  "quick_actions": ["up to 3 short follow-up prompt pills"],\n'
            '  "tool_call": null OR one of:\n'
            '    {"tool_name":"open_whitelisted_target","alias_or_name":"...","target_type":"app|folder|auto"}\n'
            '    {"tool_name":"request_unlisted_path_open","raw_path":"..."}\n'
            '    {"tool_name":"request_trash_item","raw_path":"...","reason":"..."}\n'
            '    {"tool_name":"schedule_reminder","message":"...","duration_seconds":3600,"target_iso_time":null,"commute_minutes":0,"prep_minutes":0,"recurrence":"once|daily|weekdays"}\n'
            '    {"tool_name":"manage_reminders","action":"list|snooze|cancel","reminder_id":null,"snooze_minutes":5}\n'
            '    {"tool_name":"web_browse_or_search","mode":"open_browser|deep_research","query":"...","site_hint":"youtube|google|github|null","direct_https_url":null}\n'
            '    {"tool_name":"activate_tactical_loadout","loadout_name":"..."}\n'
            '    {"tool_name":"inspect_system_or_clipboard","target":"system_telemetry|clipboard_summary"}\n'
            "}\n"
            "Rules:\n"
            "- Never fabricate paths; use open_whitelisted_target if an alias matches.\n"
            "- For departure requests ('arrive by 8 PM with 40m drive'), set target_iso_time='20:00' and commute_minutes=40.\n"
            "- Keep spoken_reply crisp and dignified; put longer details in display_markdown."
        )

    def handle_utterance(
        self,
        utterance: str,
        *,
        is_followup: bool = False,
        override_output: AssistantTurnOutput | None = None,
    ) -> TurnExecutionResult:
        """Process a user voice/text directive end-to-end through Router + Security Gate."""
        text = (utterance or "").strip()
        settings = self._get_settings()

        if settings.kill_switches.master_lockdown:
            self._audit.record(
                input_summary=text,
                tier="security_gate",
                provider="local",
                model="lockdown",
                latency_ms=0,
                tool_name="none",
                gate_decision=GateDecision.HARD_DENY.value,
                outcome="blocked_by_lockdown",
                details="Master Excommunicado Lockdown active.",
            )
            return TurnExecutionResult(
                spoken_reply="Excommunicado Lockdown is active. All execution is suspended.",
                ui_card=UICardType.CRIMSON_SECURITY_GATE,
                orb_animation=OrbAnimationPreset.CRIMSON_ALERT,
                display_markdown="**EXCOMMUNICADO LOCKDOWN ACTIVE**\nDisable Lockdown in Tray or Settings to resume operations.",
                quick_actions=[],
                tier=RouteTier.REFLEX,
                provider="security_gate",
                model="lockdown",
                latency_ms=0,
                gate_decision=GateDecision.HARD_DENY.value,
                outcome="blocked_by_lockdown",
            )

        # Reset conversation window if > 60s idle and not an explicit follow-up
        if not is_followup and (time.monotonic() - self._last_turn_ts) > 60.0:
            self._history.clear()

        messages = list(self._history) + [{"role": "user", "content": text}]

        if override_output is not None:
            route_res = RouteResult(
                output=override_output,
                tier=RouteTier.REFLEX,
                provider="injected_test",
                model="simulated-llm",
                latency_ms=1,
            )
        else:
            route_res = self._router.route_turn(
                utterance=text,
                messages=messages,
                system_prompt=self._build_system_prompt(),
                has_followup_context=is_followup or len(self._history) > 0,
                whitelist_aliases=self._whitelist.list_all_aliases(),
                loadout_names=self._loadouts.list_names(),
            )

        out = route_res.output
        self._last_turn_ts = time.monotonic()
        self._history.append({"role": "user", "content": text})
        self._history.append({"role": "assistant", "content": out.spoken_reply})

        if out.tool_call is None:
            self._audit.record(
                input_summary=text,
                tier=route_res.tier.value,
                provider=route_res.provider,
                model=route_res.model,
                latency_ms=route_res.latency_ms,
                tool_name="none",
                gate_decision="no_tool",
                outcome="responded",
                details=route_res.fallback_notes,
            )
            return TurnExecutionResult(
                spoken_reply=out.spoken_reply,
                ui_card=out.ui_card,
                orb_animation=out.orb_animation,
                display_markdown=out.display_markdown,
                quick_actions=list(out.quick_actions),
                tier=route_res.tier,
                provider=route_res.provider,
                model=route_res.model,
                latency_ms=route_res.latency_ms,
                gate_decision="no_tool",
                outcome="responded",
            )

        return self._execute_tool_safely(text, route_res, settings)

    def _execute_tool_safely(
        self,
        utterance: str,
        route_res: RouteResult,
        settings: AppSettings,
    ) -> TurnExecutionResult:
        out = route_res.output
        tool = out.tool_call
        assert tool is not None
        allowed_roots = self._whitelist.get_allowed_roots()
        switches = settings.kill_switches

        gate_decision = GateDecision.ALLOW_IMMEDIATE.value
        outcome = "executed"
        spoken = out.spoken_reply
        ui_card = out.ui_card
        orb = out.orb_animation
        markdown = out.display_markdown
        payload: dict[str, Any] = {}

        if isinstance(tool, OpenWhitelistedTargetTool):
            entry = self._whitelist.resolve_target(tool.alias_or_name, tool.target_type)
            if entry is None:
                # Never silently run an unrecognized name; route through unlisted path check or report missing
                spoken = f"'{tool.alias_or_name}' is not in your Continental whitelist."
                ui_card = UICardType.CRIMSON_SECURITY_GATE
                orb = OrbAnimationPreset.CRIMSON_ALERT
                markdown = (
                    f"**Target Not Whitelisted:** `{tool.alias_or_name}`\n\n"
                    "Add it in **Settings → Whitelist & App Scanner** to allow instant voice launch."
                )
                gate_decision = GateDecision.HARD_DENY.value
                outcome = "not_in_whitelist"
            else:
                eval_res = self._gate.evaluate_whitelisted_launch(
                    switches, entry.resolved_path, allowed_roots, is_app=entry.is_app
                )
                gate_decision = eval_res.decision.value
                if eval_res.decision == GateDecision.ALLOW_IMMEDIATE:
                    ok, msg = self._launcher.launch_whitelisted(entry.resolved_path, is_app=entry.is_app)
                    outcome = "launched" if ok else "launch_failed"
                    ui_card = UICardType.LAUNCH_CARD
                    orb = OrbAnimationPreset.TACTICAL_SWEEP
                    payload = {
                        "name": entry.alias,
                        "path": str(entry.resolved_path),
                        "is_app": entry.is_app,
                        "status": msg,
                    }
                    if not ok:
                        spoken = msg
                else:
                    spoken = eval_res.reason
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    markdown = eval_res.reason
                    outcome = "blocked_by_killswitch"

        elif isinstance(tool, RequestUnlistedPathOpenTool):
            eval_res = self._gate.evaluate_unlisted_path_open(switches, tool.raw_path, allowed_roots)
            gate_decision = eval_res.decision.value
            if eval_res.decision == GateDecision.HARD_DENY:
                spoken = "Blocked by security policy."
                ui_card = UICardType.CRIMSON_SECURITY_GATE
                orb = OrbAnimationPreset.CRIMSON_ALERT
                markdown = f"**Blocked:** {eval_res.reason}\n`{eval_res.resolved_target}`"
                outcome = "hard_denied"
            else:
                receipt = self._confirm_cb(eval_res, "Open Non-Whitelisted Path") if self._confirm_cb else None
                if receipt and receipt.is_valid_for(eval_res.action_type, eval_res.resolved_target):
                    target_path = Path(eval_res.resolved_target)
                    ok, msg = self._launcher.open_confirmed_unlisted(target_path, receipt)
                    outcome = "approved_by_mouse" if ok else "launch_failed"
                    spoken = f"Opened {target_path.name}." if ok else msg
                    ui_card = UICardType.LAUNCH_CARD
                    orb = OrbAnimationPreset.TACTICAL_SWEEP
                    payload = {"name": target_path.name, "path": str(target_path), "is_app": target_path.is_file(), "status": msg}
                else:
                    outcome = "denied_by_user"
                    spoken = "Action cancelled. Path was not opened."
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    markdown = f"**Denied by Confirmation Gate:** `{eval_res.resolved_target}`"

        elif isinstance(tool, RequestTrashItemTool):
            eval_res = self._gate.evaluate_trash_request(switches, tool.raw_path, allowed_roots)
            gate_decision = eval_res.decision.value
            if eval_res.decision == GateDecision.HARD_DENY:
                spoken = "Destructive file action blocked by security policy."
                ui_card = UICardType.CRIMSON_SECURITY_GATE
                orb = OrbAnimationPreset.CRIMSON_ALERT
                markdown = f"**Blocked:** {eval_res.reason}\n`{eval_res.resolved_target}`"
                outcome = "blocked_by_killswitch"
            else:
                receipt = (
                    self._confirm_cb(eval_res, f"Move to Recycle Bin ({tool.reason})")
                    if self._confirm_cb
                    else None
                )
                if receipt and receipt.is_valid_for(eval_res.action_type, eval_res.resolved_target):
                    ok, msg = self._launcher.trash_confirmed_path(Path(eval_res.resolved_target), receipt)
                    outcome = "approved_by_mouse" if ok else "trash_failed"
                    spoken = msg
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    markdown = msg
                else:
                    outcome = "denied_by_user"
                    spoken = "Deletion aborted. No files were touched."
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    markdown = f"**Aborted:** `{eval_res.resolved_target}` remains intact."

        elif isinstance(tool, ScheduleReminderTool):
            rec_obj: ReminderRecord
            if tool.target_iso_time:
                rec_obj = self._reminders.add_departure_reminder(
                    message=tool.message,
                    target_arrival_time=tool.target_iso_time,
                    commute_minutes=tool.commute_minutes,
                    prep_minutes=tool.prep_minutes,
                    recurrence=tool.recurrence,
                )
            else:
                dur = tool.duration_seconds or 300
                rec_obj = self._reminders.add_relative_reminder(
                    message=tool.message,
                    duration_seconds=dur,
                    recurrence=tool.recurrence,
                )
            ui_card = UICardType.COUNTDOWN_CARD
            orb = OrbAnimationPreset.CHRONO_ARC
            payload = {"reminder": rec_obj}
            outcome = "reminder_scheduled"

        elif isinstance(tool, ManageRemindersTool):
            if tool.action == "list":
                pending = self._reminders.list_pending()
                ui_card = UICardType.DEEP_ANSWER_CARD
                orb = OrbAnimationPreset.CHRONO_ARC
                if not pending:
                    spoken = "You have no pending reminders."
                    markdown = "No pending reminders scheduled."
                else:
                    lines = [
                        f"- **#{r.id}** {r.message} — due `{r.due_at_utc.astimezone().strftime('%I:%M %p')}` ({r.recurrence})"
                        for r in pending[:8]
                    ]
                    spoken = f"You have {len(pending)} pending reminder{'s' if len(pending) != 1 else ''}."
                    markdown = "\n".join(lines)
            elif tool.action == "snooze" and tool.reminder_id:
                updated = self._reminders.snooze_reminder(tool.reminder_id, tool.snooze_minutes)
                spoken = f"Snoozed reminder #{tool.reminder_id} by {tool.snooze_minutes} minutes." if updated else "Reminder not found."
            elif tool.action == "cancel" and tool.reminder_id:
                ok = self._reminders.cancel_reminder(tool.reminder_id)
                spoken = f"Cancelled reminder #{tool.reminder_id}." if ok else "Reminder not found."
            outcome = f"reminders_{tool.action}"

        elif isinstance(tool, WebBrowseOrSearchTool):
            if tool.mode == "open_browser":
                url = self._web.build_safe_url(
                    query=tool.query, site_hint=tool.site_hint, direct_https_url=tool.direct_https_url
                )
                eval_res = self._gate.evaluate_https_url(switches, url)
                gate_decision = eval_res.decision.value
                if eval_res.decision == GateDecision.ALLOW_IMMEDIATE:
                    ok, msg = self._web.open_in_browser(eval_res.resolved_target)
                    outcome = "browser_opened" if ok else "browser_failed"
                    ui_card = UICardType.WEB_INTEL_CARD
                    orb = OrbAnimationPreset.RADAR_SCAN
                    payload = {
                        "query": tool.query or eval_res.resolved_target,
                        "summary": f"Opened `{eval_res.resolved_target}` in your default browser.",
                        "sources": [{"title": tool.site_hint or "Opened URL", "domain": eval_res.resolved_target.split("/")[2], "url": eval_res.resolved_target}],
                    }
                else:
                    spoken = eval_res.reason
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    markdown = eval_res.reason
                    outcome = "blocked_by_killswitch"
            else:
                if not switches.allow_web_browsing:
                    spoken = "Web search is disabled by Critical Kill-Switch."
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    gate_decision = GateDecision.HARD_DENY.value
                    outcome = "blocked_by_killswitch"
                else:
                    tavily_key = self._vault.get_secret("tavily")
                    results = self._web.deep_search(tool.query or utterance, tavily_key=tavily_key)
                    ui_card = UICardType.WEB_INTEL_CARD
                    orb = OrbAnimationPreset.DEEP_SYNTHESIS
                    bullets = "\n".join(f"- **{r['title']}**: {r['snippet']}" for r in results[:4]) or "No web results returned."
                    payload = {
                        "query": tool.query or utterance,
                        "summary": bullets,
                        "sources": results[:5],
                    }
                    if results and not markdown:
                        markdown = bullets
                    outcome = "web_researched"

        elif isinstance(tool, ActivateTacticalLoadoutTool):
            res = self._loadouts.execute_loadout(tool.loadout_name, switches=switches)
            ui_card = UICardType.LOADOUT_CARD
            orb = OrbAnimationPreset.TACTICAL_SWEEP
            payload = res
            spoken = res.get("spoken", spoken)
            outcome = "loadout_executed" if res.get("ok") else "loadout_partial_or_blocked"

        elif isinstance(tool, InspectSystemOrClipboardTool):
            if tool.target == "clipboard_summary":
                if not switches.allow_clipboard_read:
                    spoken = "Clipboard reading is disabled. Enable it in Settings under Security Controls."
                    ui_card = UICardType.CRIMSON_SECURITY_GATE
                    orb = OrbAnimationPreset.CRIMSON_ALERT
                    gate_decision = GateDecision.HARD_DENY.value
                    outcome = "blocked_by_killswitch"
                else:
                    clip = self._system_tools.read_clipboard_text()
                    ui_card = UICardType.DEEP_ANSWER_CARD
                    orb = OrbAnimationPreset.DEEP_SYNTHESIS
                    markdown = f"**Clipboard Snapshot ({len(clip)} chars):**\n```\n{clip[:1200]}\n```"
                    spoken = "Clipboard captured." if clip else "Your clipboard is currently empty."
                    outcome = "clipboard_read"
            else:
                telem = self._system_tools.get_telemetry()
                ui_card = UICardType.TELEMETRY_CARD
                orb = OrbAnimationPreset.TACTICAL_SWEEP
                payload = telem
                batt = f" Battery at {telem['battery_percent']}%." if telem.get("battery_percent") is not None else ""
                spoken = f"CPU at {telem['cpu_percent']} percent, memory at {telem['ram_percent']} percent.{batt}"
                outcome = "telemetry_read"

        self._audit.record(
            input_summary=utterance,
            tier=route_res.tier.value,
            provider=route_res.provider,
            model=route_res.model,
            latency_ms=route_res.latency_ms,
            tool_name=tool.tool_name,
            gate_decision=gate_decision,
            outcome=outcome,
            details=route_res.fallback_notes or markdown[:200],
        )

        return TurnExecutionResult(
            spoken_reply=spoken,
            ui_card=ui_card,
            orb_animation=orb,
            display_markdown=markdown,
            quick_actions=list(out.quick_actions),
            tier=route_res.tier,
            provider=route_res.provider,
            model=route_res.model,
            latency_ms=route_res.latency_ms,
            gate_decision=gate_decision,
            outcome=outcome,
            card_payload=payload,
        )

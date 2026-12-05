"""Tactical Loadouts runner: executes multi-step workspace routines through PolicyGate."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from john_wick.config import CriticalKillSwitches
from john_wick.execution.app_launcher import AppLauncher
from john_wick.execution.web_engine import WebEngine
from john_wick.execution.whitelist_manager import WhitelistManager
from john_wick.security.policy_gate import GateDecision, SecurityPolicyGate
from john_wick.storage.reminder_store import ReminderStore


@dataclass(frozen=True)
class LoadoutDefinition:
    name: str
    aliases: tuple[str, ...]
    description: str
    apps: tuple[str, ...]
    folders: tuple[str, ...]
    urls: tuple[str, ...]
    timer_minutes: int
    timer_label: str


class LoadoutRunner:
    """Loads config/loadouts.json and runs multi-step workspace actions safely."""

    def __init__(
        self,
        *,
        loadouts_path: Path,
        whitelist: WhitelistManager,
        launcher: AppLauncher,
        web: WebEngine,
        reminders: ReminderStore,
        policy_gate: SecurityPolicyGate,
    ) -> None:
        self.loadouts_path = loadouts_path
        self._whitelist = whitelist
        self._launcher = launcher
        self._web = web
        self._reminders = reminders
        self._gate = policy_gate
        self._items: list[LoadoutDefinition] = []
        self.reload()

    def reload(self) -> None:
        if not self.loadouts_path.exists():
            self._items = []
            return
        try:
            raw = json.loads(self.loadouts_path.read_text(encoding="utf-8"))
            parsed: list[LoadoutDefinition] = []
            for item in raw.get("loadouts", []):
                parsed.append(
                    LoadoutDefinition(
                        name=str(item.get("name", "")).strip(),
                        aliases=tuple(str(a).strip().lower() for a in item.get("aliases", [])),
                        description=str(item.get("description", "")),
                        apps=tuple(str(a) for a in item.get("apps", [])),
                        folders=tuple(str(f) for f in item.get("folders", [])),
                        urls=tuple(str(u) for u in item.get("urls", [])),
                        timer_minutes=int(item.get("timer_minutes", 0)),
                        timer_label=str(item.get("timer_label", "")),
                    )
                )
            self._items = [p for p in parsed if p.name]
        except (OSError, ValueError):
            self._items = []

    def list_loadouts(self) -> list[LoadoutDefinition]:
        return list(self._items)

    def list_names(self) -> list[str]:
        return [l.name for l in self._items]

    def resolve(self, name_or_alias: str) -> LoadoutDefinition | None:
        needle = (name_or_alias or "").strip().lower()
        for item in self._items:
            if item.name.lower() == needle or needle in item.aliases:
                return item
        for item in self._items:
            if needle in item.name.lower() or any(needle in a for a in item.aliases):
                return item
        return None

    def execute_loadout(
        self, name_or_alias: str, *, switches: CriticalKillSwitches
    ) -> dict[str, Any]:
        loadout = self.resolve(name_or_alias)
        if loadout is None:
            return {
                "ok": False,
                "name": name_or_alias,
                "steps": [],
                "spoken": f"No tactical loadout named '{name_or_alias}' was found.",
            }

        allowed_roots = self._whitelist.get_allowed_roots()
        steps: list[dict[str, str]] = []

        for folder_alias in loadout.folders:
            entry = self._whitelist.resolve_target(folder_alias, "folder")
            if entry:
                ev = self._gate.evaluate_whitelisted_launch(
                    switches, entry.resolved_path, allowed_roots, is_app=False
                )
                if ev.decision == GateDecision.ALLOW_IMMEDIATE:
                    ok, msg = self._launcher.launch_whitelisted(entry.resolved_path, is_app=False)
                    steps.append({"label": f"Folder: {entry.alias}", "status": "ok" if ok else msg})
                else:
                    steps.append({"label": f"Folder: {entry.alias}", "status": f"blocked: {ev.reason}"})

        for app_alias in loadout.apps:
            entry = self._whitelist.resolve_target(app_alias, "app")
            if entry:
                ev = self._gate.evaluate_whitelisted_launch(
                    switches, entry.resolved_path, allowed_roots, is_app=True
                )
                if ev.decision == GateDecision.ALLOW_IMMEDIATE:
                    ok, msg = self._launcher.launch_whitelisted(entry.resolved_path, is_app=True)
                    steps.append({"label": f"App: {entry.alias}", "status": "ok" if ok else msg})
                else:
                    steps.append({"label": f"App: {entry.alias}", "status": f"blocked: {ev.reason}"})

        for url in loadout.urls:
            ev = self._gate.evaluate_https_url(switches, url)
            if ev.decision == GateDecision.ALLOW_IMMEDIATE:
                ok, msg = self._web.open_in_browser(ev.resolved_target)
                steps.append({"label": f"Web: {url}", "status": "ok" if ok else msg})
            else:
                steps.append({"label": f"Web: {url}", "status": f"blocked: {ev.reason}"})

        if loadout.timer_minutes > 0:
            label = loadout.timer_label or f"{loadout.name} Timer"
            self._reminders.add_relative_reminder(
                message=label, duration_seconds=loadout.timer_minutes * 60
            )
            steps.append({"label": f"Focus Timer ({loadout.timer_minutes}m)", "status": "armed"})

        return {
            "ok": True,
            "name": loadout.name,
            "description": loadout.description,
            "steps": steps,
            "spoken": f"{loadout.name} deployed.",
        }

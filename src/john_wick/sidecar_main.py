"""Headless Python Sidecar Entrypoint supervised by Tauri v2 + Windows Job Object."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import logging
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Ensure src/ is importable when invoked as `python -m john_wick.sidecar_main`
_SRC_DIR = Path(__file__).resolve().parents[1]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from john_wick.audio.model_manager import CURATED_VOICES, ModelManager
from john_wick.audio.pipeline import AudioPipeline
from john_wick.audio.stt import FasterWhisperSTT
from john_wick.audio.tts import VoiceEngine
from john_wick.audio.wake_word import VoskWakeWordSpotter
from john_wick.config import (
    AppPaths,
    AppSettings,
    PreferencesConfig,
    read_non_secret_env_file,
    set_windows_startup,
)
from john_wick.core.agent import JohnWickAgent
from john_wick.core.router import ModelRouter
from john_wick.execution.app_launcher import AppLauncher
from john_wick.execution.loadouts import LoadoutRunner
from john_wick.execution.scheduler import ReminderSchedulerDaemon
from john_wick.execution.system_tools import SystemTools
from john_wick.execution.weather import WeatherService
from john_wick.execution.web_engine import WebEngine
from john_wick.execution.whitelist_manager import WhitelistManager
from john_wick.logging_setup import setup_logging
from john_wick.security.policy_gate import GateDecision, SecurityPolicyGate
from john_wick.security.vault import EncryptedVault
from john_wick.server.event_bus import EventBus
from john_wick.server.gate_broker import GateBroker
from john_wick.server.protocol import Cmd
from john_wick.server.ws_server import LocalWebSocketServer
from john_wick.storage.audit_ledger import AuditLedger
from john_wick.storage.database import DatabaseManager
from john_wick.storage.reminder_store import ReminderRecord, ReminderStore

log = logging.getLogger("john_wick.sidecar")


def start_parent_watchdog(parent_pid: int) -> None:
    """Exit sidecar immediately if parent Tauri process dies (redundant to Job Object)."""
    if parent_pid <= 0 or os.name != "nt":
        return

    def _watch() -> None:
        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        handle = kernel32.OpenProcess(SYNCHRONIZE, 0, int(parent_pid))
        if not handle:
            os._exit(0)
        try:
            kernel32.WaitForSingleObject(handle, INFINITE)
        finally:
            kernel32.CloseHandle(handle)
        os._exit(0)

    t = threading.Thread(target=_watch, name="ParentWatchdog", daemon=True)
    t.start()


class JohnWickCore:
    """Headless orchestrator wiring Vault, DB, Router, Execution, Audio, and WS Server."""

    def __init__(self, paths: AppPaths, *, dev_mode: bool = False) -> None:
        self.paths = paths
        self._dev_mode = dev_mode
        self.paths.ensure_dirs()
        self.event_bus = EventBus()

        env_flags = read_non_secret_env_file(self.paths.root_dir / ".env")
        log_level = env_flags.get("JOHN_WICK_LOG_LEVEL", "INFO")

        self.vault = EncryptedVault(self.paths.vault_path)
        self.logger = setup_logging(
            self.paths.logs_dir,
            level=log_level,
            secret_supplier=self.vault.active_secret_values,
        )

        self.db = DatabaseManager(self.paths.db_path)
        self._settings_lock = threading.RLock()
        self._settings: AppSettings = self.db.load_settings()

        self.reminders = ReminderStore(self.db)
        self.audit = AuditLedger(self.db)
        self.policy_gate = SecurityPolicyGate(self.paths.vault_path, self.paths.db_path)

        self.whitelist = WhitelistManager(self.paths.whitelist_path)
        self.launcher = AppLauncher()
        self.web = WebEngine()
        self.weather = WeatherService()
        self.loadouts = LoadoutRunner(
            loadouts_path=self.paths.loadouts_path,
            whitelist=self.whitelist,
            launcher=self.launcher,
            web=self.web,
            reminders=self.reminders,
            policy_gate=self.policy_gate,
        )
        self.system_tools = SystemTools()

        self.router = ModelRouter(
            self.vault,
            self.get_settings,
            settings_saver=self.save_settings,
            trace_cb=lambda tr: self.event_bus.publish("router_trace", tr),
        )
        self.gate_broker = GateBroker(self.event_bus)

        self.agent = JohnWickAgent(
            router=self.router,
            policy_gate=self.policy_gate,
            reminder_store=self.reminders,
            audit_ledger=self.audit,
            whitelist_manager=self.whitelist,
            app_launcher=self.launcher,
            web_engine=self.web,
            loadout_runner=self.loadouts,
            system_tools=self.system_tools,
            settings_supplier=self.get_settings,
            vault=self.vault,
            confirmation_handler=self.gate_broker.request,
        )

        self.model_manager = ModelManager(self.paths.models_dir)
        self.wake_spotter = VoskWakeWordSpotter(self.model_manager.vosk_dir)
        self.stt = FasterWhisperSTT(
            self.model_manager.whisper_dir, model_size=self._settings.stt_model_size
        )
        self.wake_verifier_stt = FasterWhisperSTT(
            self.model_manager.whisper_dir, model_size="tiny.en"
        )
        self.tts = VoiceEngine(self.model_manager)

        self.pipeline = AudioPipeline(
            agent=self.agent,
            wake_spotter=self.wake_spotter,
            stt=self.stt,
            wake_verifier_stt=self.wake_verifier_stt,
            tts=self.tts,
            settings_supplier=self.get_settings,
            vault_supplier=self.vault.get_secret,
            publish_event=self.event_bus.publish,
            on_local_ui_action=self._handle_local_ui_action,
        )

        self.scheduler = ReminderSchedulerDaemon(self.reminders, on_due=self._on_reminder_due)
        self._shutdown_event: asyncio.Event | None = None
        self._last_due_reminder: dict[str, Any] | None = None

    def get_settings(self) -> AppSettings:
        with self._settings_lock:
            return self._settings.model_copy(deep=True)

    def save_settings(self, new_settings: AppSettings) -> None:
        with self._settings_lock:
            self._settings = new_settings.model_copy(deep=True)
            self.db.save_settings(self._settings)
        self.pipeline.refresh_settings()

    def _on_reminder_due(self, rec: ReminderRecord) -> None:
        self.pipeline.speak_alert(f"Reminder: {rec.message}")
        payload = {
            "id": rec.id,
            "message": rec.message,
            "due_at_utc": rec.due_at_utc.isoformat(),
            "recurrence": rec.recurrence,
            "is_overdue": rec.is_overdue,
        }
        self._last_due_reminder = payload
        self.event_bus.publish("reminder_due", payload)

    def get_replay_events(self, role: str) -> list[tuple[str, dict[str, Any]]]:
        if role == "gate":
            active = self.gate_broker.get_active_request()
            return [("gate_request", active)] if active else []
        if role == "alert" and self._last_due_reminder is not None:
            return [("reminder_due", self._last_due_reminder)]
        return []

    def _handle_local_ui_action(self, action: str) -> None:
        self.event_bus.publish("ui_action", {"action": action})
        if action == "shutdown" and self._shutdown_event is not None:
            loop = self.event_bus._loop
            if loop and not loop.is_closed():
                loop.call_soon_threadsafe(self._shutdown_event.set)

    async def handle_command(self, cmd: Cmd, role: str) -> dict[str, Any]:
        args = cmd.args
        c = cmd.cmd

        if c == "submit_text":
            text = str(args.get("text", "")).strip()
            if not text:
                raise ValueError("Empty directive.")
            self.pipeline.submit_text_command(text)
            return {"queued": True}

        if c == "trigger_listen":
            self.pipeline.trigger_listen()
            return {"listening": True}

        if c == "cancel":
            self.pipeline.cancel_active()
            return {"cancelled": True}

        if c == "gate_respond":
            ok, msg = self.gate_broker.respond(
                nonce=str(args.get("nonce", "")),
                approve=bool(args.get("approve", False)),
                client_role=role,
            )
            return {"accepted": ok, "message": msg}

        if c == "shutdown":
            if self._shutdown_event is not None:
                self._shutdown_event.set()
            return {"shutting_down": True}

        if c == "settings.get":
            return {"settings": self.get_settings().model_dump(mode="json")}

        if c == "settings.set":
            patch = args.get("settings") or args
            merged = self.get_settings().model_dump(mode="json")
            for k, v in patch.items():
                if k in merged:
                    if isinstance(merged[k], dict) and isinstance(v, dict):
                        merged[k].update(v)
                    else:
                        merged[k] = v
            updated = AppSettings.model_validate(merged)
            self.save_settings(updated)
            return {"settings": updated.model_dump(mode="json")}

        if c == "get_preferences":
            return {"preferences": self.get_settings().preferences.model_dump(mode="json")}

        if c == "set_preferences":
            patch = args.get("preferences") or args
            current = self.get_settings()
            merged_prefs = current.preferences.model_dump(mode="json")
            for k, v in patch.items():
                if k in merged_prefs:
                    merged_prefs[k] = v
            new_prefs = PreferencesConfig.model_validate(merged_prefs)
            current.preferences = new_prefs
            current.start_with_windows = new_prefs.auto_start_windows
            self.save_settings(current)
            if new_prefs.auto_sync_wake_word and self.pipeline is not None:
                self.pipeline.set_assistant_name(new_prefs.assistant_name)
            startup_msg = ""
            if not self._dev_mode:
                _, startup_msg = set_windows_startup(new_prefs.auto_start_windows)
            prefs_dict = new_prefs.model_dump(mode="json")
            self.event_bus.publish("preferences_updated", prefs_dict)
            return {"preferences": prefs_dict, "startup_status": startup_msg}

        if c == "vault.status":
            from john_wick.security.vault import SUPPORTED_PROVIDERS

            return {
                "has_pin": self.vault.has_pin,
                "unlocked": self.vault.is_ui_unlocked,
                "providers": {p: self.vault.mask_secret(p) for p in SUPPORTED_PROVIDERS},
            }

        if c == "vault.set":
            self.vault.set_secret(str(args["provider"]), str(args["api_key"]))
            return {"saved": True}

        if c == "vault.clear":
            self.vault.delete_secret(str(args["provider"]))
            return {"cleared": True}

        if c == "vault.unlock":
            ok = self.vault.unlock_with_pin(str(args.get("pin", "")))
            return {"unlocked": ok}

        if c == "vault.set_pin":
            self.vault.set_pin(args.get("pin"))
            return {"has_pin": self.vault.has_pin}

        if c == "router.validate_automap":
            prov = str(args.get("provider", "gemini"))
            apply_slots = bool(args.get("apply_slots", True))
            return await asyncio.to_thread(
                self.router.validate_and_automap, prov, apply_slots=apply_slots
            )

        if c == "models.status":
            s = self.get_settings()
            return self.model_manager.status_snapshot(s.voice_id, s.stt_model_size)

        if c == "models.download":
            kind = str(args.get("kind", "vosk"))
            target = str(args.get("target", ""))

            def _prog(pct: int, msg: str) -> None:
                self.event_bus.publish(
                    "download_progress", {"kind": kind, "target": target, "percent": pct, "message": msg}
                )

            def _run() -> dict[str, Any]:
                if kind == "vosk":
                    self.model_manager.download_vosk_model(_prog)
                    self.wake_spotter.load(hair_trigger=self.get_settings().hair_trigger_mode)
                elif kind == "whisper":
                    size = target or self.get_settings().stt_model_size
                    self.model_manager.download_whisper_model(size, _prog)
                elif kind == "voice":
                    vid = target or self.get_settings().voice_id
                    self.model_manager.download_voice(vid, _prog)
                else:
                    raise ValueError(f"Unknown model kind '{kind}'")
                return self.model_manager.status_snapshot(
                    self.get_settings().voice_id, self.get_settings().stt_model_size
                )

            return await asyncio.to_thread(_run)

        if c == "mic.list":
            import sounddevice as sd

            devices = []
            default_in = None
            try:
                default_in = sd.default.device[0]
            except Exception:
                pass
            for idx, dev in enumerate(sd.query_devices()):
                if dev.get("max_input_channels", 0) > 0:
                    devices.append(
                        {
                            "index": idx,
                            "name": str(dev.get("name", f"Device {idx}")),
                            "is_default": idx == default_in,
                        }
                    )
            return {"devices": devices}

        if c == "mic.test":
            dev_idx = args.get("device_index", self.get_settings().mic_device_index)
            dur = float(args.get("duration_s", 2.0))
            return await asyncio.to_thread(self.pipeline.run_mic_level_probe, dur, dev_idx)

        if c == "calibrate.start":
            dev_idx = args.get("device_index", self.get_settings().mic_device_index)
            return await asyncio.to_thread(self.pipeline.run_wake_calibration_step, 8.0, dev_idx)

        if c == "voice.preview":
            vid = str(args.get("voice_id", self.get_settings().voice_id))
            text = str(
                args.get(
                    "text",
                    "Good evening, sir. All Continental systems are online and standing by.",
                )
            )
            el_key = self.vault.get_secret("elevenlabs")
            threading.Thread(
                target=self.tts.speak,
                kwargs={
                    "text": text,
                    "voice_id": vid,
                    "elevenlabs_key": el_key,
                    "tts_rms_cb": self.pipeline._emit_tts_rms,
                },
                daemon=True,
            ).start()
            return {"playing": True, "voice_id": vid}

        if c == "whitelist.list":
            return {
                "entries": [
                    {
                        "alias": e.alias,
                        "path": str(e.resolved_path),
                        "description": e.description,
                        "is_app": e.is_app,
                    }
                    for e in self.whitelist.list_entries()
                ]
            }

        if c == "whitelist.add":
            self.whitelist.add_entry(
                alias=str(args["alias"]),
                raw_path=str(args["raw_path"]),
                is_app=bool(args.get("is_app", False)),
                description=str(args.get("description", "User added")),
                add_base_dir=not bool(args.get("is_app", False)),
            )
            return {"added": True}

        if c == "whitelist.remove":
            ok = self.whitelist.remove_entry(str(args["alias"]), is_app=bool(args.get("is_app", False)))
            return {"removed": ok}

        if c == "whitelist.scan":
            items = await asyncio.to_thread(self.whitelist.scan_installed_apps_and_folders, 60)
            return {
                "discovered": [
                    {"name": i.name, "raw_path": i.raw_path, "is_app": i.is_app, "category": i.category}
                    for i in items
                ]
            }

        if c == "reminders.list":
            recs = self.reminders.list_pending()
            return {
                "reminders": [
                    {
                        "id": r.id,
                        "message": r.message,
                        "due_at_utc": r.due_at_utc.isoformat(),
                        "mode": r.mode,
                        "recurrence": r.recurrence,
                        "metadata": r.metadata,
                        "is_overdue": r.is_overdue,
                    }
                    for r in recs
                ]
            }

        if c == "reminders.extend":
            rec = self.reminders.extend_reminder(int(args["id"]), int(args.get("minutes", 5)))
            return {"updated": rec is not None}

        if c == "reminders.cancel":
            return {"cancelled": self.reminders.cancel_reminder(int(args["id"]))}

        if c == "reminders.snooze":
            rec = self.reminders.snooze_reminder(int(args["id"]), int(args.get("minutes", 5)))
            return {"snoozed": rec is not None}

        if c == "reminders.complete":
            self.reminders.mark_completed(int(args["id"]))
            return {"completed": True}

        if c == "loadouts.list":
            return {
                "loadouts": [
                    {
                        "name": l.name,
                        "description": l.description,
                        "apps": list(l.apps),
                        "folders": list(l.folders),
                        "urls": list(l.urls),
                        "timer_minutes": l.timer_minutes,
                    }
                    for l in self.loadouts.list_loadouts()
                ]
            }

        if c == "loadouts.deploy":
            res = await asyncio.to_thread(
                self.loadouts.execute_loadout,
                str(args["name"]),
                switches=self.get_settings().kill_switches,
            )
            return res

        if c == "audit.list":
            entries = self.audit.list_recent(
                limit=int(args.get("limit", 100)),
                filter_gate=args.get("filter_gate"),
            )
            return {
                "entries": [
                    {
                        "id": e.id,
                        "timestamp_utc": e.timestamp_utc,
                        "input_summary": e.input_summary,
                        "tier": e.tier,
                        "provider": e.provider,
                        "model": e.model,
                        "latency_ms": e.latency_ms,
                        "tool_name": e.tool_name,
                        "gate_decision": e.gate_decision,
                        "outcome": e.outcome,
                        "details": e.details,
                    }
                    for e in entries
                ]
            }

        if c == "telemetry.get":
            return await asyncio.to_thread(self.system_tools.get_telemetry)

        if c == "weather.get":
            city = str(args.get("city", self.get_settings().weather_city))
            return await asyncio.to_thread(self.weather.get_weather, city)

        if c == "web.open":
            url = str(args.get("url", ""))
            ev = self.policy_gate.evaluate_https_url(self.get_settings().kill_switches, url)
            if ev.decision != GateDecision.ALLOW_IMMEDIATE:
                return {"opened": False, "reason": ev.reason}
            ok, msg = self.web.open_in_browser(ev.resolved_target)
            return {"opened": ok, "message": msg}

        if c == "security.set_lockdown":
            s = self.get_settings()
            locked = args.get("locked")
            s.kill_switches.master_lockdown = (
                not s.kill_switches.master_lockdown if locked is None else bool(locked)
            )
            self.save_settings(s)
            return {"master_lockdown": s.kill_switches.master_lockdown, "settings": s.model_dump(mode="json")}

        if c == "security.set_mode":
            from john_wick.config import BackgroundMode

            s = self.get_settings()
            mode = args.get("mode")
            if mode in ("always_on_sentinel", "hotkey_stealth"):
                s.background_mode = BackgroundMode(mode)
            else:
                s.background_mode = (
                    BackgroundMode.HOTKEY_STEALTH
                    if s.background_mode == BackgroundMode.ALWAYS_ON_SENTINEL
                    else BackgroundMode.ALWAYS_ON_SENTINEL
                )
            self.save_settings(s)
            return {"background_mode": s.background_mode.value, "settings": s.model_dump(mode="json")}

        if c == "data.import_legacy":
            legacy_dir = Path(str(args.get("source_dir", "")))
            if not legacy_dir.exists():
                return {"imported": False, "reason": "Legacy directory not found."}
            copied = []
            for fname in ("vault.enc", "john_wick.db"):
                src = legacy_dir / fname
                if src.exists():
                    shutil.copy2(src, self.paths.data_dir / fname)
                    copied.append(fname)
            self.vault = EncryptedVault(self.paths.vault_path)
            return {"imported": True, "files": copied}

        raise ValueError(f"Unhandled command '{c}'")


async def run_sidecar(
    *,
    paths: AppPaths,
    tokens: dict[str, str],
    parent_pid: int,
    dev_mode: bool,
) -> None:
    if parent_pid > 0:
        start_parent_watchdog(parent_pid)

    core = JohnWickCore(paths, dev_mode=dev_mode)
    shutdown_ev = asyncio.Event()
    core._shutdown_event = shutdown_ev

    ws = LocalWebSocketServer(
        tokens=tokens,
        event_bus=core.event_bus,
        handler=core.handle_command,
        dev_mode=dev_mode,
        on_client_connected=core.get_replay_events,
    )
    port = await ws.start()
    core.scheduler.start()
    core.pipeline.start()

    # Handshake line consumed by Tauri sidecar supervisor
    print(f"READY {json.dumps({'port': port})}", flush=True)

    await shutdown_ev.wait()
    core.scheduler.stop()
    core.pipeline.stop()
    try:
        await asyncio.wait_for(ws.stop(), timeout=0.3)
    except Exception:
        pass
    core.db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes Headless Sidecar")
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--data-dir", type=str, default=None)
    args = parser.parse_args()

    data_path = Path(args.data_dir) if args.data_dir else None
    paths = AppPaths(data_dir=data_path)

    if args.self_check:
        core = JohnWickCore(paths, dev_mode=dev_mode)
        telem = core.system_tools.get_telemetry()
        core.db.close()
        print(f"SELF_CHECK_OK | cpu={telem['cpu_percent']}% ram={telem['ram_percent']}%")
        return 0

    # Read single-line JSON handshake from stdin
    raw_line = sys.stdin.readline()
    if not raw_line:
        print("Missing stdin handshake", file=sys.stderr, flush=True)
        return 2
    hs = json.loads(raw_line)
    tokens = {str(k): str(v) for k, v in (hs.get("tokens") or {}).items()}
    parent_pid = int(hs.get("parent_pid", 0))
    dev_mode = bool(hs.get("dev", args.dev))
    hs_data_dir = hs.get("data_dir")
    if hs_data_dir:
        paths = AppPaths(data_dir=Path(str(hs_data_dir)))

    asyncio.run(
        run_sidecar(
            paths=paths,
            tokens=tokens,
            parent_pid=parent_pid,
            dev_mode=dev_mode,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

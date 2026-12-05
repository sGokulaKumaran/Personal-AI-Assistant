"""Main application bootstrap for John Wick — The Continental Edition."""

from __future__ import annotations

import argparse
import ctypes
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

# Ensure `src/` is importable when running `python main.py` directly
_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from john_wick.audio.model_manager import ModelManager
from john_wick.audio.pipeline import AudioPipeline
from john_wick.audio.stt import FasterWhisperSTT
from john_wick.audio.tts import VoiceEngine
from john_wick.audio.wake_word import VoskWakeWordSpotter
from john_wick.config import (
    AppPaths,
    AppSettings,
    BackgroundMode,
    OverlayAnchor,
    read_non_secret_env_file,
)
from john_wick.core.agent import JohnWickAgent
from john_wick.core.router import ModelRouter
from john_wick.execution.app_launcher import AppLauncher
from john_wick.execution.loadouts import LoadoutRunner
from john_wick.execution.scheduler import ReminderSchedulerDaemon
from john_wick.execution.system_tools import SystemTools
from john_wick.execution.web_engine import WebEngine
from john_wick.execution.whitelist_manager import WhitelistManager
from john_wick.logging_setup import setup_logging
from john_wick.security.policy_gate import ConfirmationReceipt, PolicyEvaluation, SecurityPolicyGate
from john_wick.security.vault import EncryptedVault
from john_wick.storage.audit_ledger import AuditLedger
from john_wick.storage.database import DatabaseManager
from john_wick.storage.reminder_store import ReminderRecord, ReminderStore
from john_wick.ui.confirmation_dialog import CrimsonConfirmationDialog
from john_wick.ui.overlay_window import OverlayWindow
from john_wick.ui.reminder_modal import ReminderModal
from john_wick.ui.settings_window import SettingsWindow
from john_wick.ui.tray import ContinentalTrayIcon, build_continental_crest_icon


class _UIBridge(QObject):
    """Thread-safe bridge marshaling background-thread dialogs onto the Qt main thread."""

    request_confirm_signal = Signal(object, str, object, object)
    reminder_due_signal = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.request_confirm_signal.connect(
            self._show_confirm_dialog, Qt.ConnectionType.QueuedConnection
        )

    @Slot(object, str, object, object)
    def _show_confirm_dialog(
        self,
        evaluation: PolicyEvaluation,
        title: str,
        done_event: threading.Event,
        box: dict,
    ) -> None:
        dlg = CrimsonConfirmationDialog(evaluation, title)
        dlg.exec()
        box["receipt"] = dlg.receipt
        done_event.set()


class JohnWickApplication:
    """Assembles all 4 architectural layers cleanly."""

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.paths.ensure_dirs()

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
        self.loadouts = LoadoutRunner(
            loadouts_path=self.paths.loadouts_path,
            whitelist=self.whitelist,
            launcher=self.launcher,
            web=self.web,
            reminders=self.reminders,
            policy_gate=self.policy_gate,
        )
        self.system_tools = SystemTools()

        self.router = ModelRouter(self.vault, self.get_settings)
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
        )

        self.model_manager = ModelManager(self.paths.models_dir)
        self.wake_spotter = VoskWakeWordSpotter(self.model_manager.vosk_dir)
        self.stt = FasterWhisperSTT(
            self.model_manager.whisper_dir, model_size=self._settings.stt_model_size
        )
        self.tts = VoiceEngine(self.model_manager)

        self.pipeline = AudioPipeline(
            agent=self.agent,
            wake_spotter=self.wake_spotter,
            stt=self.stt,
            tts=self.tts,
            settings_supplier=self.get_settings,
            vault_supplier=self.vault.get_secret,
        )

    def get_settings(self) -> AppSettings:
        with self._settings_lock:
            return self._settings.model_copy(deep=True)

    def save_settings(self, new_settings: AppSettings) -> None:
        with self._settings_lock:
            self._settings = new_settings.model_copy(deep=True)
            self.db.save_settings(self._settings)
        self.pipeline.refresh_settings()

    def run_gui(self) -> int:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        app.setWindowIcon(build_continental_crest_icon(self._settings.kill_switches.master_lockdown))

        bridge = _UIBridge()

        def _confirm_from_any_thread(
            evaluation: PolicyEvaluation, title: str
        ) -> ConfirmationReceipt | None:
            if threading.current_thread() is threading.main_thread():
                dlg = CrimsonConfirmationDialog(evaluation, title)
                dlg.exec()
                return dlg.receipt
            ev = threading.Event()
            box: dict = {"receipt": None}
            bridge.request_confirm_signal.emit(evaluation, title, ev, box)
            ev.wait(timeout=35.0)
            return box.get("receipt")

        self.agent.set_confirmation_handler(_confirm_from_any_thread)

        overlay = OverlayWindow(
            reminder_store=self.reminders,
            settings_supplier=self.get_settings,
        )
        settings_win = SettingsWindow(
            vault=self.vault,
            router=self.router,
            model_manager=self.model_manager,
            voice_engine=self.tts,
            whitelist=self.whitelist,
            reminders=self.reminders,
            loadouts=self.loadouts,
            audit_ledger=self.audit,
            settings_supplier=self.get_settings,
            settings_saver=self.save_settings,
        )
        tray = ContinentalTrayIcon(self.get_settings())

        # Wire pipeline -> overlay
        self.pipeline.state_changed.connect(overlay.on_pipeline_state)
        self.pipeline.mic_rms_updated.connect(overlay.orb.set_mic_rms)
        self.pipeline.tts_rms_updated.connect(overlay.orb.set_tts_rms)
        self.pipeline.wake_detected.connect(overlay.on_wake_detected)
        self.pipeline.transcript_ready.connect(overlay.on_transcript_ready)
        self.pipeline.turn_completed.connect(overlay.on_turn_completed)

        # Wire overlay -> pipeline & settings
        overlay.mic_clicked.connect(self.pipeline.trigger_listen)
        overlay.text_submitted.connect(self.pipeline.submit_text_command)
        overlay.settings_requested.connect(lambda: (settings_win.refresh_all_views(), settings_win.show(), settings_win.raise_()))

        def _save_overlay_pos(x: int, y: int) -> None:
            s = self.get_settings()
            s.overlay_anchor = OverlayAnchor.CUSTOM
            s.overlay_x = x
            s.overlay_y = y
            self.save_settings(s)

        overlay.position_changed.connect(_save_overlay_pos)

        # Wire tray & settings sync
        def _apply_mode(mode_val: str) -> None:
            s = self.get_settings()
            s.background_mode = BackgroundMode(mode_val)
            self.save_settings(s)
            tray.sync_settings(s)

        def _apply_lockdown(locked: bool) -> None:
            s = self.get_settings()
            s.kill_switches.master_lockdown = locked
            self.save_settings(s)
            tray.sync_settings(s)

        def _on_settings_saved(s: AppSettings) -> None:
            tray.sync_settings(s)
            overlay.apply_anchor_position()

        settings_win.settings_saved.connect(_on_settings_saved)
        tray.summon_requested.connect(lambda: overlay.summon_and_focus(open_text=True))
        tray.settings_requested.connect(lambda: (settings_win.refresh_all_views(), settings_win.show(), settings_win.raise_()))
        tray.mode_changed.connect(_apply_mode)
        tray.lockdown_toggled.connect(_apply_lockdown)

        # Reminder Scheduler Daemon
        def _on_reminder_due(rec: ReminderRecord) -> None:
            bridge.reminder_due_signal.emit(rec)

        def _show_reminder_modal(rec: ReminderRecord) -> None:
            self.pipeline.speak_alert(f"Reminder: {rec.message}")
            modal = ReminderModal(rec, self.reminders)
            modal.show()
            modal.raise_()
            modal.activateWindow()

        bridge.reminder_due_signal.connect(_show_reminder_modal)
        scheduler = ReminderSchedulerDaemon(self.reminders, on_due=_on_reminder_due)

        def _shutdown() -> None:
            scheduler.stop()
            self.pipeline.stop()
            tray.hide()
            self.db.close()
            app.quit()

        tray.quit_requested.connect(_shutdown)

        tray.show()
        scheduler.start()
        self.pipeline.start()

        # Show brief non-intrusive welcome summon on startup so user knows John Wick is alive
        overlay.summon_and_focus(open_text=False)
        return app.exec()


def _acquire_single_instance_mutex() -> object | None:
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, "Local\\JohnWickContinentalSingleInstanceMutex")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def main() -> int:
    parser = argparse.ArgumentParser(description="John Wick — The Continental Desktop Assistant")
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Verify imports, database schema, vault, and security policy gate without launching GUI.",
    )
    args = parser.parse_args()

    paths = AppPaths()
    if args.self_check:
        core = JohnWickApplication(paths)
        telem = core.system_tools.get_telemetry()
        core.db.close()
        print(f"SELF_CHECK_OK | cpu={telem['cpu_percent']}% ram={telem['ram_percent']}%")
        return 0

    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        print("John Wick is already running in the system tray.")
        return 0

    core = JohnWickApplication(paths)
    return core.run_gui()


if __name__ == "__main__":
    raise SystemExit(main())

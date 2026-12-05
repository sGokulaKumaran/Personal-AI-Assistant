"""6-Tab 'Continental Control Room' Settings Window."""

from __future__ import annotations

import threading
from typing import Callable

import sounddevice as sd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from john_wick.audio.model_manager import CURATED_VOICES, ModelManager
from john_wick.audio.tts import VoiceEngine
from john_wick.config import (
    AppSettings,
    BackgroundMode,
    OverlayAnchor,
    set_windows_startup,
)
from john_wick.core.router import ModelRouter
from john_wick.execution.loadouts import LoadoutRunner
from john_wick.execution.whitelist_manager import WhitelistManager
from john_wick.security.vault import EncryptedVault, VaultLockedError
from john_wick.storage.audit_ledger import AuditLedger
from john_wick.storage.reminder_store import ReminderStore
from john_wick.ui.theme import CONTINENTAL_QSS


class SettingsWindow(QMainWindow):
    """Comprehensive 6-tab Continental Control Room for Vault, Router, Voices, Security, Whitelist, and Audit."""

    settings_saved = Signal(object)
    _download_progress = Signal(int, str)
    _download_finished = Signal(bool, str)
    _models_discovered = Signal(str, list, str)

    def __init__(
        self,
        *,
        vault: EncryptedVault,
        router: ModelRouter,
        model_manager: ModelManager,
        voice_engine: VoiceEngine,
        whitelist: WhitelistManager,
        reminders: ReminderStore,
        loadouts: LoadoutRunner,
        audit_ledger: AuditLedger,
        settings_supplier: Callable[[], AppSettings],
        settings_saver: Callable[[AppSettings], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._vault = vault
        self._router = router
        self._models = model_manager
        self._tts = voice_engine
        self._whitelist = whitelist
        self._reminders = reminders
        self._loadouts = loadouts
        self._audit = audit_ledger
        self._get_settings = settings_supplier
        self._save_settings = settings_saver

        self.setWindowTitle("John Wick — Continental Control Room")
        self.resize(980, 680)
        self.setStyleSheet(CONTINENTAL_QSS)

        self._download_progress.connect(self._on_dl_progress)
        self._download_finished.connect(self._on_dl_finished)
        self._models_discovered.connect(self._on_models_discovered)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        banner = QHBoxLayout()
        title = QLabel("THE CONTINENTAL // CONTROL ROOM")
        title.setStyleSheet("color: #D4AF37; font-size: 16px; font-weight: 700; letter-spacing: 1px;")
        subtitle = QLabel("All API keys encrypted with Windows DPAPI + AES-256-GCM")
        subtitle.setStyleSheet("color: #9CA3AF; font-size: 12px;")
        banner.addWidget(title)
        banner.addStretch()
        banner.addWidget(subtitle)
        root.addLayout(banner)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_vault_router_tab(), "Encrypted Vault && Router")
        self.tabs.addTab(self._build_voice_audio_tab(), "Voice && Audio Lab")
        self.tabs.addTab(self._build_security_bg_tab(), "Security && Background")
        self.tabs.addTab(self._build_whitelist_tab(), "Whitelist && Scanner")
        self.tabs.addTab(self._build_reminders_loadouts_tab(), "Reminders && Loadouts")
        self.tabs.addTab(self._build_audit_tab(), "Audit Ledger")
        root.addWidget(self.tabs)

        footer = QHBoxLayout()
        footer.addStretch()
        save_btn = QPushButton("Save && Apply All Settings")
        save_btn.setObjectName("GoldButton")
        save_btn.clicked.connect(self._apply_all_settings)
        footer.addWidget(save_btn)
        root.addLayout(footer)

        self.setCentralWidget(central)
        self.refresh_all_views()

    # ------------------------------------------------------------------ Tab 1
    def _build_vault_router_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        vault_box = QGroupBox("Encrypted API Key Vault (data/vault.enc)")
        v_layout = QVBoxLayout(vault_box)

        pin_row = QHBoxLayout()
        self._vault_status_lbl = QLabel("Vault Status: Ready")
        self._vault_status_lbl.setStyleSheet("color: #10B981; font-weight: 600;")
        unlock_btn = QPushButton("Unlock Vault PIN")
        unlock_btn.clicked.connect(self._unlock_vault_pin)
        set_pin_btn = QPushButton("Set / Change Vault PIN")
        set_pin_btn.clicked.connect(self._set_vault_pin)
        pin_row.addWidget(self._vault_status_lbl)
        pin_row.addStretch()
        pin_row.addWidget(unlock_btn)
        pin_row.addWidget(set_pin_btn)
        v_layout.addLayout(pin_row)

        form = QFormLayout()
        self._key_inputs: dict[str, QLineEdit] = {}
        self._key_badges: dict[str, QLabel] = {}
        provider_labels = [
            ("gemini", "Google Gemini API Key (Primary)"),
            ("groq", "Groq API Key (Ultra-Fast Optional)"),
            ("openrouter", "OpenRouter API Key (Optional)"),
            ("openai_compat", "Custom OpenAI/Ollama Key (Optional)"),
            ("tavily", "Tavily Search API Key (Optional)"),
            ("elevenlabs", "ElevenLabs Voice Key (Optional)"),
        ]
        for prov_id, label_txt in provider_labels:
            row = QHBoxLayout()
            inp = QLineEdit()
            inp.setEchoMode(QLineEdit.EchoMode.Password)
            inp.setPlaceholderText("Enter new key to encrypt & store...")
            badge = QLabel("Not set")
            badge.setFixedWidth(120)
            badge.setStyleSheet("color: #9CA3AF; font-family: 'Consolas', monospace; font-size: 11px;")
            save_k = QPushButton("Encrypt && Save")
            save_k.setObjectName("GoldButton")
            save_k.clicked.connect(lambda _c=False, p=prov_id: self._save_single_key(p))
            clear_k = QPushButton("Clear")
            clear_k.setObjectName("CrimsonButton")
            clear_k.clicked.connect(lambda _c=False, p=prov_id: self._clear_single_key(p))
            row.addWidget(inp, stretch=1)
            row.addWidget(badge)
            row.addWidget(save_k)
            row.addWidget(clear_k)
            self._key_inputs[prov_id] = inp
            self._key_badges[prov_id] = badge
            form.addRow(label_txt, row)
        v_layout.addLayout(form)
        layout.addWidget(vault_box)

        router_box = QGroupBox("3-Tier Dynamic Model Router")
        r_layout = QVBoxLayout(router_box)

        disc_row = QHBoxLayout()
        self._discover_provider = QComboBox()
        self._discover_provider.addItems(["gemini", "groq", "openrouter", "openai_compat"])
        fetch_btn = QPushButton("Fetch My Available Models")
        fetch_btn.setObjectName("GoldButton")
        fetch_btn.clicked.connect(self._fetch_models_clicked)
        self._custom_url_input = QLineEdit()
        self._custom_url_input.setPlaceholderText("Custom OpenAI/Ollama URL (e.g. http://localhost:11434/v1)")
        disc_row.addWidget(QLabel("Provider:"))
        disc_row.addWidget(self._discover_provider)
        disc_row.addWidget(fetch_btn)
        disc_row.addWidget(self._custom_url_input, stretch=1)
        r_layout.addLayout(disc_row)

        tier_form = QFormLayout()
        self._tier_widgets: dict[str, tuple[QComboBox, QComboBox]] = {}
        tier_defaults = {
            "reflex": ("Reflex Tier (Fast: Greetings, App Open, Timers)", ["gemini-2.5-flash-lite", "llama-3.1-8b-instant", "gemini-2.5-flash"]),
            "balanced": ("Balanced Tier (Normal Chat, Departure Math, Web Open)", ["gemini-2.5-flash", "llama-3.3-70b-versatile", "google/gemini-2.5-flash"]),
            "high_table": ("High-Table Tier (Deep Research, Complex & Creative)", ["gemini-2.5-pro", "gemini-2.5-flash", "google/gemini-2.5-pro"]),
        }
        for tier_key, (label_txt, defaults) in tier_defaults.items():
            row = QHBoxLayout()
            p_combo = QComboBox()
            p_combo.addItems(["gemini", "groq", "openrouter", "openai_compat"])
            m_combo = QComboBox()
            m_combo.setEditable(True)
            m_combo.addItems(defaults)
            row.addWidget(p_combo)
            row.addWidget(m_combo, stretch=1)
            self._tier_widgets[tier_key] = (p_combo, m_combo)
            tier_form.addRow(label_txt, row)
        r_layout.addLayout(tier_form)
        layout.addWidget(router_box)
        layout.addStretch()
        return tab

    # ------------------------------------------------------------------ Tab 2
    def _build_voice_audio_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        voice_box = QGroupBox("John Wick Voice Persona (Male & Female Models)")
        vf = QFormLayout(voice_box)
        v_row = QHBoxLayout()
        self._voice_combo = QComboBox()
        for vid, prof in CURATED_VOICES.items():
            self._voice_combo.addItem(f"{prof.display_name} [{prof.gender.upper()}]", vid)
        preview_btn = QPushButton("Preview Voice")
        preview_btn.setObjectName("GoldButton")
        preview_btn.clicked.connect(self._preview_voice)
        dl_voice_btn = QPushButton("Download Selected Neural Voice")
        dl_voice_btn.clicked.connect(self._download_selected_voice)
        v_row.addWidget(self._voice_combo, stretch=1)
        v_row.addWidget(preview_btn)
        v_row.addWidget(dl_voice_btn)
        vf.addRow("Active Voice:", v_row)
        self._voice_status_lbl = QLabel("Instant Windows SAPI active; neural Piper ONNX ready on download.")
        self._voice_status_lbl.setStyleSheet("color: #9CA3AF; font-size: 11px;")
        vf.addRow("Voice Engine:", self._voice_status_lbl)
        layout.addWidget(voice_box)

        models_box = QGroupBox("Local CPU Models (0 MB Idle VRAM)")
        mf = QFormLayout(models_box)
        self._vosk_status_lbl = QLabel()
        dl_vosk_btn = QPushButton("Download Offline Wake-Word Model ('Hey John' / 'Hey Wick')")
        dl_vosk_btn.clicked.connect(self._download_vosk)
        row_vosk = QHBoxLayout()
        row_vosk.addWidget(self._vosk_status_lbl, stretch=1)
        row_vosk.addWidget(dl_vosk_btn)
        mf.addRow("Wake-Word (Vosk):", row_vosk)

        self._stt_combo = QComboBox()
        self._stt_combo.addItems(["base.en", "small.en", "tiny.en"])
        dl_whisper_btn = QPushButton("Pre-Cache Whisper STT")
        dl_whisper_btn.clicked.connect(self._download_whisper)
        row_stt = QHBoxLayout()
        row_stt.addWidget(self._stt_combo, stretch=1)
        row_stt.addWidget(dl_whisper_btn)
        mf.addRow("Command STT (CPU int8):", row_stt)

        self._dl_bar = QProgressBar()
        self._dl_bar.setValue(0)
        self._dl_label = QLabel("Ready")
        self._dl_label.setStyleSheet("color: #9CA3AF; font-size: 11px;")
        mf.addRow("Download Progress:", self._dl_bar)
        mf.addRow("", self._dl_label)
        layout.addWidget(models_box)

        wake_box = QGroupBox("Microphone, Wake-Word & Follow-Up Behavior")
        wf = QFormLayout(wake_box)
        self._mic_combo = QComboBox()
        self._populate_mics()
        self._hair_trigger_cb = QCheckBox("Hair-Trigger Mode (also wake on bare 'John' or 'Wick')")
        self._followup_spin = QDoubleSpinBox()
        self._followup_spin.setRange(0.0, 15.0)
        self._followup_spin.setSingleStep(1.0)
        self._followup_spin.setSuffix(" seconds")
        wf.addRow("Input Device:", self._mic_combo)
        wf.addRow("Wake Trigger:", self._hair_trigger_cb)
        wf.addRow("Follow-Up Window:", self._followup_spin)
        layout.addWidget(wake_box)
        layout.addStretch()
        return tab

    # ------------------------------------------------------------------ Tab 3
    def _build_security_bg_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        bg_box = QGroupBox("Background Lifecycle & Overlay Placement")
        bf = QFormLayout(bg_box)
        self._bg_mode_combo = QComboBox()
        self._bg_mode_combo.addItem("Always-On Sentinel (Tray + Wake-Word Mic Active)", BackgroundMode.ALWAYS_ON_SENTINEL.value)
        self._bg_mode_combo.addItem("Hotkey-Only Stealth (Tray + Mic Closed Until Hotkey)", BackgroundMode.HOTKEY_STEALTH.value)
        self._startup_cb = QCheckBox("Start John Wick automatically with Windows (HKCU user startup)")
        self._anchor_combo = QComboBox()
        self._anchor_combo.addItem("Top-Center Spotlight", OverlayAnchor.TOP_CENTER.value)
        self._anchor_combo.addItem("Bottom-Center Dock", OverlayAnchor.BOTTOM_CENTER.value)
        self._anchor_combo.addItem("Top-Right Corner", OverlayAnchor.TOP_RIGHT.value)
        self._anchor_combo.addItem("Custom Dragged Coordinates", OverlayAnchor.CUSTOM.value)
        self._hotkey_input = QLineEdit()
        bf.addRow("Background Mode:", self._bg_mode_combo)
        bf.addRow("Global Summon Hotkey:", self._hotkey_input)
        bf.addRow("Overlay Anchor:", self._anchor_combo)
        bf.addRow("Windows Boot:", self._startup_cb)
        layout.addWidget(bg_box)

        sec_box = QGroupBox("Critical Process Kill-Switches (Code-Enforced)")
        sl = QVBoxLayout(sec_box)
        self._sw_lockdown = QCheckBox("EXCOMMUNICADO MASTER LOCKDOWN (Halts Mic + Blocks ALL OS Execution)")
        self._sw_lockdown.setStyleSheet("color: #EF4444; font-weight: 700;")
        self._sw_whitelisted = QCheckBox("Enable Whitelisted App & Folder Launch")
        self._sw_web = QCheckBox("Enable Web Browsing & Live Web Intelligence")
        self._sw_unlisted_gate = QCheckBox("Enable Non-Whitelisted Path Requests (via Mouse-Only Crimson Gate)")
        self._sw_trash = QCheckBox("Enable File/Folder Move-to-Recycle-Bin (via Mouse-Only Crimson Gate; OFF by default)")
        self._sw_clipboard = QCheckBox("Enable Opt-In Clipboard Reading ('Summarize what I copied')")
        for cb in (
            self._sw_lockdown,
            self._sw_whitelisted,
            self._sw_web,
            self._sw_unlisted_gate,
            self._sw_trash,
            self._sw_clipboard,
        ):
            sl.addWidget(cb)
        layout.addWidget(sec_box)
        layout.addStretch()
        return tab

    # ------------------------------------------------------------------ Tab 4
    def _build_whitelist_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        bar = QHBoxLayout()
        scan_btn = QPushButton("Scan Installed Apps && User Folders")
        scan_btn.setObjectName("GoldButton")
        scan_btn.clicked.connect(self._scan_and_import_apps)
        add_folder_btn = QPushButton("Add Folder...")
        add_folder_btn.clicked.connect(lambda: self._add_custom_whitelist(is_app=False))
        add_app_btn = QPushButton("Add App (.exe/.lnk)...")
        add_app_btn.clicked.connect(lambda: self._add_custom_whitelist(is_app=True))
        del_btn = QPushButton("Remove Selected")
        del_btn.setObjectName("CrimsonButton")
        del_btn.clicked.connect(self._remove_selected_whitelist)
        bar.addWidget(scan_btn)
        bar.addWidget(add_folder_btn)
        bar.addWidget(add_app_btn)
        bar.addStretch()
        bar.addWidget(del_btn)
        layout.addLayout(bar)

        self._wl_table = QTableWidget(0, 4)
        self._wl_table.setHorizontalHeaderLabels(["Type", "Alias", "Resolved Path", "Description"])
        self._wl_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._wl_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self._wl_table)
        return tab

    # ------------------------------------------------------------------ Tab 5
    def _build_reminders_loadouts_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        rem_box = QGroupBox("Active SQLite Reminders")
        rl = QVBoxLayout(rem_box)
        r_bar = QHBoxLayout()
        ref_r = QPushButton("Refresh")
        ref_r.clicked.connect(self._refresh_reminders_table)
        cancel_r = QPushButton("Cancel Selected")
        cancel_r.setObjectName("CrimsonButton")
        cancel_r.clicked.connect(self._cancel_selected_reminder)
        r_bar.addStretch()
        r_bar.addWidget(ref_r)
        r_bar.addWidget(cancel_r)
        rl.addLayout(r_bar)

        self._rem_table = QTableWidget(0, 5)
        self._rem_table.setHorizontalHeaderLabels(["ID", "Message", "Due (Local)", "Mode", "Recurrence"])
        self._rem_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._rem_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        rl.addWidget(self._rem_table)
        layout.addWidget(rem_box)

        lo_box = QGroupBox("Tactical Loadouts (config/loadouts.json)")
        ll = QVBoxLayout(lo_box)
        self._lo_table = QTableWidget(0, 3)
        self._lo_table.setHorizontalHeaderLabels(["Loadout Name", "Targets", "Description"])
        self._lo_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._lo_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        ll.addWidget(self._lo_table)

        lo_bar = QHBoxLayout()
        lo_bar.addStretch()
        run_lo = QPushButton("Deploy Selected Loadout")
        run_lo.setObjectName("GoldButton")
        run_lo.clicked.connect(self._deploy_selected_loadout)
        lo_bar.addWidget(run_lo)
        ll.addLayout(lo_bar)
        layout.addWidget(lo_box)
        return tab

    # ------------------------------------------------------------------ Tab 6
    def _build_audit_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        bar = QHBoxLayout()
        self._audit_filter = QComboBox()
        self._audit_filter.addItems(["ALL", "allow_immediate", "require_mouse_confirmation", "hard_deny", "no_tool"])
        self._audit_filter.currentTextChanged.connect(lambda _t: self._refresh_audit_table())
        ref_btn = QPushButton("Refresh Ledger")
        ref_btn.setObjectName("GoldButton")
        ref_btn.clicked.connect(self._refresh_audit_table)
        bar.addWidget(QLabel("Gate Filter:"))
        bar.addWidget(self._audit_filter)
        bar.addStretch()
        bar.addWidget(ref_btn)
        layout.addLayout(bar)

        self._audit_table = QTableWidget(0, 7)
        self._audit_table.setHorizontalHeaderLabels(
            ["UTC Time", "Command", "Tier", "Provider / Model", "Latency", "Gate Decision", "Outcome"]
        )
        self._audit_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._audit_table)
        return tab

    # ------------------------------------------------------------------ Refresh & Actions
    def refresh_all_views(self) -> None:
        settings = self._get_settings()
        self._refresh_vault_badges()
        self._custom_url_input.setText(settings.router.custom_openai_base_url)
        for tier_key, slot in (
            ("reflex", settings.router.reflex),
            ("balanced", settings.router.balanced),
            ("high_table", settings.router.high_table),
        ):
            p_combo, m_combo = self._tier_widgets[tier_key]
            p_combo.setCurrentText(slot.provider)
            m_combo.setCurrentText(slot.model)

        idx = self._voice_combo.findData(settings.voice_id)
        if idx >= 0:
            self._voice_combo.setCurrentIndex(idx)
        self._stt_combo.setCurrentText(settings.stt_model_size)
        self._hair_trigger_cb.setChecked(settings.hair_trigger_mode)
        self._followup_spin.setValue(settings.followup_window_seconds)
        self._vosk_status_lbl.setText(
            "Installed (Ready)" if self._models.is_vosk_ready() else "Not downloaded (Click to download ~40 MB)"
        )
        self._update_voice_status_label()

        bg_idx = self._bg_mode_combo.findData(settings.background_mode.value)
        if bg_idx >= 0:
            self._bg_mode_combo.setCurrentIndex(bg_idx)
        anc_idx = self._anchor_combo.findData(settings.overlay_anchor.value)
        if anc_idx >= 0:
            self._anchor_combo.setCurrentIndex(anc_idx)
        self._hotkey_input.setText(settings.hotkey)
        self._startup_cb.setChecked(settings.start_with_windows)

        ks = settings.kill_switches
        self._sw_lockdown.setChecked(ks.master_lockdown)
        self._sw_whitelisted.setChecked(ks.allow_whitelisted_launch)
        self._sw_web.setChecked(ks.allow_web_browsing)
        self._sw_unlisted_gate.setChecked(ks.allow_non_whitelisted_gate)
        self._sw_trash.setChecked(ks.allow_recycle_bin_delete)
        self._sw_clipboard.setChecked(ks.allow_clipboard_read)

        self._refresh_whitelist_table()
        self._refresh_reminders_table()
        self._refresh_loadouts_table()
        self._refresh_audit_table()

    def _refresh_vault_badges(self) -> None:
        if self._vault.has_pin and not self._vault.is_ui_unlocked:
            self._vault_status_lbl.setText("Vault PIN Locked (Unlock to modify keys)")
            self._vault_status_lbl.setStyleSheet("color: #EF4444; font-weight: 700;")
        else:
            self._vault_status_lbl.setText("Encrypted Vault Unlocked (DPAPI + AES-256-GCM)")
            self._vault_status_lbl.setStyleSheet("color: #10B981; font-weight: 600;")
        for prov_id, badge in self._key_badges.items():
            masked = self._vault.mask_secret(prov_id)
            badge.setText(masked if masked else "Not set")
            badge.setStyleSheet(
                "color: #10B981; font-family: 'Consolas', monospace; font-size: 11px;"
                if masked
                else "color: #9CA3AF; font-family: 'Consolas', monospace; font-size: 11px;"
            )

    def _unlock_vault_pin(self) -> None:
        pin, ok = QInputDialog.getText(self, "Unlock Encrypted Vault", "Enter Vault PIN:", QLineEdit.EchoMode.Password)
        if ok:
            if self._vault.unlock_with_pin(pin):
                self._refresh_vault_badges()
            else:
                QMessageBox.warning(self, "Vault Locked", "Incorrect Vault PIN.")

    def _set_vault_pin(self) -> None:
        if not self._vault.is_ui_unlocked:
            QMessageBox.warning(self, "Vault Locked", "Unlock the Vault with your current PIN first.")
            return
        pin, ok = QInputDialog.getText(
            self,
            "Set / Clear Vault PIN",
            "Enter a new Vault PIN (leave blank to remove PIN):",
            QLineEdit.EchoMode.Password,
        )
        if ok:
            self._vault.set_pin(pin)
            self._refresh_vault_badges()

    def _save_single_key(self, provider: str) -> None:
        val = self._key_inputs[provider].text().strip()
        if not val:
            QMessageBox.information(self, "Encrypted Vault", "Enter an API key first.")
            return
        try:
            self._vault.set_secret(provider, val)
            self._key_inputs[provider].clear()
            self._refresh_vault_badges()
        except VaultLockedError as exc:
            QMessageBox.warning(self, "Vault Locked", str(exc))

    def _clear_single_key(self, provider: str) -> None:
        try:
            self._vault.delete_secret(provider)
            self._refresh_vault_badges()
        except VaultLockedError as exc:
            QMessageBox.warning(self, "Vault Locked", str(exc))

    def _fetch_models_clicked(self) -> None:
        prov = self._discover_provider.currentText()

        def _worker() -> None:
            try:
                models = self._router.discover_models(prov)
                self._models_discovered.emit(prov, models, "")
            except Exception as exc:
                self._models_discovered.emit(prov, [], str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_models_discovered(self, provider: str, models: list, error: str) -> None:
        if error:
            QMessageBox.warning(self, "Model Discovery", error)
            return
        if not models:
            QMessageBox.information(self, "Model Discovery", f"No models returned by {provider}.")
            return
        for p_combo, m_combo in self._tier_widgets.values():
            if p_combo.currentText() == provider:
                cur = m_combo.currentText()
                m_combo.clear()
                m_combo.addItems(models)
                if cur:
                    m_combo.setCurrentText(cur)
        QMessageBox.information(self, "Model Discovery", f"Loaded {len(models)} models from {provider}.")

    def _populate_mics(self) -> None:
        self._mic_combo.clear()
        self._mic_combo.addItem("System Default Microphone", None)
        try:
            for idx, dev in enumerate(sd.query_devices()):
                if dev.get("max_input_channels", 0) > 0:
                    self._mic_combo.addItem(f"[{idx}] {dev.get('name', 'Mic')}", idx)
        except Exception:
            pass

    def _update_voice_status_label(self) -> None:
        vid = self._voice_combo.currentData()
        if vid and self._models.is_voice_neural_ready(vid):
            self._voice_status_lbl.setText("Neural Piper ONNX voice installed and active.")
        else:
            self._voice_status_lbl.setText("Instant Windows SAPI active (Click Download for Neural Piper ONNX).")

    def _preview_voice(self) -> None:
        vid = self._voice_combo.currentData() or "john_male"
        el_key = self._vault.get_secret("elevenlabs")
        threading.Thread(
            target=self._tts.speak,
            kwargs={
                "text": "Good evening. All Continental systems are armed and standing by.",
                "voice_id": vid,
                "elevenlabs_key": el_key,
            },
            daemon=True,
        ).start()

    def _download_selected_voice(self) -> None:
        vid = self._voice_combo.currentData() or "john_male"

        def _work() -> None:
            try:
                self._models.download_voice(
                    vid, progress_cb=lambda pct, msg: self._download_progress.emit(pct, msg)
                )
                self._download_finished.emit(True, f"Neural voice '{vid}' installed.")
            except Exception as exc:
                self._download_finished.emit(False, f"Download failed: {exc}")

        threading.Thread(target=_work, daemon=True).start()

    def _download_vosk(self) -> None:
        def _work() -> None:
            try:
                self._models.download_vosk_model(
                    progress_cb=lambda pct, msg: self._download_progress.emit(pct, msg)
                )
                self._download_finished.emit(True, "Offline Vosk wake-word model installed.")
            except Exception as exc:
                self._download_finished.emit(False, f"Vosk download failed: {exc}")

        threading.Thread(target=_work, daemon=True).start()

    def _download_whisper(self) -> None:
        size = self._stt_combo.currentText()

        def _work() -> None:
            try:
                self._models.download_whisper_model(
                    size, progress_cb=lambda pct, msg: self._download_progress.emit(pct, msg)
                )
                self._download_finished.emit(True, f"Whisper '{size}' cached locally.")
            except Exception as exc:
                self._download_finished.emit(False, f"Whisper download failed: {exc}")

        threading.Thread(target=_work, daemon=True).start()

    def _on_dl_progress(self, pct: int, msg: str) -> None:
        self._dl_bar.setValue(pct)
        self._dl_label.setText(msg)

    def _on_dl_finished(self, ok: bool, msg: str) -> None:
        self._dl_bar.setValue(100 if ok else 0)
        self._dl_label.setText(msg)
        self._vosk_status_lbl.setText(
            "Installed (Ready)" if self._models.is_vosk_ready() else "Not downloaded"
        )
        self._update_voice_status_label()

    def _refresh_whitelist_table(self) -> None:
        entries = self._whitelist.list_entries()
        self._wl_table.setRowCount(len(entries))
        for r, entry in enumerate(entries):
            self._wl_table.setItem(r, 0, QTableWidgetItem("App" if entry.is_app else "Folder"))
            self._wl_table.setItem(r, 1, QTableWidgetItem(entry.alias))
            self._wl_table.setItem(r, 2, QTableWidgetItem(str(entry.resolved_path)))
            self._wl_table.setItem(r, 3, QTableWidgetItem(entry.description))

    def _add_custom_whitelist(self, *, is_app: bool) -> None:
        if is_app:
            path, _ = QFileDialog.getOpenFileName(self, "Select Application", "", "Executables (*.exe *.lnk);;All (*.*)")
        else:
            path = QFileDialog.getExistingDirectory(self, "Select Folder")
        if not path:
            return
        from pathlib import Path

        default_alias = Path(path).stem.lower() or Path(path).name.lower()
        alias, ok = QInputDialog.getText(self, "Voice Alias", "Voice command alias for this target:", text=default_alias)
        if ok and alias.strip():
            self._whitelist.add_entry(
                alias=alias.strip(),
                raw_path=path,
                is_app=is_app,
                description="User added",
                add_base_dir=not is_app,
            )
            self._refresh_whitelist_table()

    def _remove_selected_whitelist(self) -> None:
        row = self._wl_table.currentRow()
        if row < 0:
            return
        is_app = self._wl_table.item(row, 0).text() == "App"
        alias = self._wl_table.item(row, 1).text()
        self._whitelist.remove_entry(alias, is_app=is_app)
        self._refresh_whitelist_table()

    def _scan_and_import_apps(self) -> None:
        discovered = self._whitelist.scan_installed_apps_and_folders(limit=50)
        if not discovered:
            QMessageBox.information(self, "Scanner", "No additional Start Menu apps or user folders found.")
            return
        existing = {e.alias.lower() for e in self._whitelist.list_entries()}
        added = 0
        for item in discovered:
            if item.name.lower() not in existing:
                self._whitelist.add_entry(
                    alias=item.name,
                    raw_path=item.raw_path,
                    is_app=item.is_app,
                    description=item.category,
                    add_base_dir=not item.is_app,
                )
                added += 1
        self._refresh_whitelist_table()
        QMessageBox.information(
            self,
            "Whitelist Scanner",
            f"Discovered {len(discovered)} items and imported {added} new entries into config/whitelist.json.",
        )

    def _refresh_reminders_table(self) -> None:
        pending = self._reminders.list_pending()
        self._rem_table.setRowCount(len(pending))
        for r, rec in enumerate(pending):
            self._rem_table.setItem(r, 0, QTableWidgetItem(str(rec.id)))
            self._rem_table.setItem(r, 1, QTableWidgetItem(rec.message))
            self._rem_table.setItem(r, 2, QTableWidgetItem(rec.due_at_utc.astimezone().strftime("%Y-%m-%d %I:%M %p")))
            self._rem_table.setItem(r, 3, QTableWidgetItem(rec.mode))
            self._rem_table.setItem(r, 4, QTableWidgetItem(rec.recurrence))

    def _cancel_selected_reminder(self) -> None:
        row = self._rem_table.currentRow()
        if row < 0:
            return
        rid = int(self._rem_table.item(row, 0).text())
        self._reminders.cancel_reminder(rid)
        self._refresh_reminders_table()

    def _refresh_loadouts_table(self) -> None:
        items = self._loadouts.list_loadouts()
        self._lo_table.setRowCount(len(items))
        for r, lo in enumerate(items):
            targets = ", ".join(list(lo.folders) + list(lo.apps) + list(lo.urls))
            self._lo_table.setItem(r, 0, QTableWidgetItem(lo.name))
            self._lo_table.setItem(r, 1, QTableWidgetItem(targets))
            self._lo_table.setItem(r, 2, QTableWidgetItem(lo.description))

    def _deploy_selected_loadout(self) -> None:
        row = self._lo_table.currentRow()
        if row < 0:
            return
        name = self._lo_table.item(row, 0).text()
        res = self._loadouts.execute_loadout(name, switches=self._get_settings().kill_switches)
        QMessageBox.information(self, "Tactical Loadout", res.get("spoken", "Executed."))
        self._refresh_reminders_table()

    def _refresh_audit_table(self) -> None:
        entries = self._audit.list_recent(limit=100, filter_gate=self._audit_filter.currentText())
        self._audit_table.setRowCount(len(entries))
        for r, e in enumerate(entries):
            self._audit_table.setItem(r, 0, QTableWidgetItem(e.timestamp_utc[11:19]))
            self._audit_table.setItem(r, 1, QTableWidgetItem(e.input_summary))
            self._audit_table.setItem(r, 2, QTableWidgetItem(e.tier))
            self._audit_table.setItem(r, 3, QTableWidgetItem(f"{e.provider}/{e.model}"))
            self._audit_table.setItem(r, 4, QTableWidgetItem(f"{e.latency_ms} ms"))
            self._audit_table.setItem(r, 5, QTableWidgetItem(e.gate_decision))
            self._audit_table.setItem(r, 6, QTableWidgetItem(e.outcome))

    def _apply_all_settings(self) -> None:
        s = self._get_settings()
        s.router.custom_openai_base_url = self._custom_url_input.text().strip() or "https://openrouter.ai/api/v1"
        s.router.reflex.provider = self._tier_widgets["reflex"][0].currentText()
        s.router.reflex.model = self._tier_widgets["reflex"][1].currentText().strip()
        s.router.balanced.provider = self._tier_widgets["balanced"][0].currentText()
        s.router.balanced.model = self._tier_widgets["balanced"][1].currentText().strip()
        s.router.high_table.provider = self._tier_widgets["high_table"][0].currentText()
        s.router.high_table.model = self._tier_widgets["high_table"][1].currentText().strip()

        s.voice_id = self._voice_combo.currentData() or "john_male"
        s.stt_model_size = self._stt_combo.currentText()
        s.mic_device_index = self._mic_combo.currentData()
        s.hair_trigger_mode = self._hair_trigger_cb.isChecked()
        s.followup_window_seconds = float(self._followup_spin.value())

        s.background_mode = BackgroundMode(self._bg_mode_combo.currentData())
        s.overlay_anchor = OverlayAnchor(self._anchor_combo.currentData())
        s.hotkey = self._hotkey_input.text().strip() or "<ctrl>+<alt>+w"

        want_startup = self._startup_cb.isChecked()
        if want_startup != s.start_with_windows:
            ok, msg = set_windows_startup(want_startup)
            if ok:
                s.start_with_windows = want_startup
            else:
                QMessageBox.warning(self, "Windows Startup", msg)

        s.kill_switches.master_lockdown = self._sw_lockdown.isChecked()
        s.kill_switches.allow_whitelisted_launch = self._sw_whitelisted.isChecked()
        s.kill_switches.allow_web_browsing = self._sw_web.isChecked()
        s.kill_switches.allow_non_whitelisted_gate = self._sw_unlisted_gate.isChecked()
        s.kill_switches.allow_recycle_bin_delete = self._sw_trash.isChecked()
        s.kill_switches.allow_clipboard_read = self._sw_clipboard.isChecked()

        self._save_settings(s)
        self.settings_saved.emit(s)
        QMessageBox.information(self, "Continental Control Room", "Settings encrypted & saved.")

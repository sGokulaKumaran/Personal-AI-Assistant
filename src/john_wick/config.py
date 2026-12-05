"""Runtime configuration, path resolution, Critical Kill-Switches, and Windows startup helpers."""

from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class BackgroundMode(str, Enum):
    ALWAYS_ON_SENTINEL = "always_on_sentinel"
    HOTKEY_STEALTH = "hotkey_stealth"


class OverlayAnchor(str, Enum):
    TOP_CENTER = "top_center"
    BOTTOM_CENTER = "bottom_center"
    TOP_RIGHT = "top_right"
    CUSTOM = "custom"


class CriticalKillSwitches(BaseModel):
    """Hard architectural kill-switches enforced before any OS execution."""

    model_config = ConfigDict(extra="forbid")

    master_lockdown: bool = False
    allow_whitelisted_launch: bool = True
    allow_web_browsing: bool = True
    allow_non_whitelisted_gate: bool = True
    allow_recycle_bin_delete: bool = False  # Must default to False
    allow_clipboard_read: bool = False  # Opt-in only


class ModelSlotConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "gemini"
    model: str = "gemini-2.5-flash"


class RouterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reflex: ModelSlotConfig = Field(
        default_factory=lambda: ModelSlotConfig(provider="gemini", model="gemini-2.5-flash-lite")
    )
    balanced: ModelSlotConfig = Field(
        default_factory=lambda: ModelSlotConfig(provider="gemini", model="gemini-2.5-flash")
    )
    high_table: ModelSlotConfig = Field(
        default_factory=lambda: ModelSlotConfig(provider="gemini", model="gemini-2.5-pro")
    )
    custom_openai_base_url: str = "https://openrouter.ai/api/v1"


class PreferencesConfig(BaseModel):
    """User-configurable identity, style, and desktop behavior preferences."""

    model_config = ConfigDict(extra="forbid")

    assistant_name: str = "Hermes"
    user_callsign: str = "Sir"
    response_style: Literal["concise", "detailed", "tactical"] = "tactical"
    hud_accent: Literal["cyan", "gold", "emerald", "crimson"] = "cyan"
    auto_sync_wake_word: bool = True
    auto_start_windows: bool = False
    launch_minimized: bool = False


class AppSettings(BaseModel):
    """Persistent user settings stored in SQLite app_settings table."""

    model_config = ConfigDict(extra="ignore")

    background_mode: BackgroundMode = BackgroundMode.ALWAYS_ON_SENTINEL
    start_with_windows: bool = False
    hair_trigger_mode: bool = False
    followup_window_seconds: float = 6.0
    hotkey: str = "<ctrl>+<alt>+w"
    stt_model_size: str = "base.en"
    voice_id: str = "jarvis_butler"
    mic_device_index: int | None = None
    overlay_anchor: OverlayAnchor = OverlayAnchor.TOP_CENTER
    overlay_x: int | None = None
    overlay_y: int | None = None
    weather_city: str = ""
    ui_sounds: bool = True
    wake_threshold: float = 0.6
    noise_floor: float = 0.012
    hud_edge: str = "right"
    onboarding_complete: bool = False
    validated_models: dict[str, list[str]] = Field(default_factory=dict)
    invalid_models: dict[str, list[str]] = Field(default_factory=dict)
    kill_switches: CriticalKillSwitches = Field(default_factory=CriticalKillSwitches)
    router: RouterConfig = Field(default_factory=RouterConfig)
    preferences: PreferencesConfig = Field(default_factory=PreferencesConfig)


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class AppPaths:
    """Resolved workspace and runtime storage paths."""

    def __init__(self, root_dir: Path | None = None, data_dir: Path | None = None) -> None:
        self.root_dir: Path = (root_dir or get_project_root()).resolve()
        self.config_dir: Path = self.root_dir / "config"
        env_data = os.environ.get("JOHN_WICK_DATA_DIR", "").strip()
        if data_dir is not None:
            self.data_dir = data_dir.resolve()
        elif env_data:
            cand = Path(env_data)
            self.data_dir = cand if cand.is_absolute() else (self.root_dir / cand).resolve()
        else:
            self.data_dir = (self.root_dir / "data").resolve()

        self.models_dir: Path = self.data_dir / "models"
        self.logs_dir: Path = self.data_dir / "logs"
        self.vault_path: Path = self.data_dir / "vault.enc"
        self.db_path: Path = self.data_dir / "john_wick.db"
        self.whitelist_path: Path = self.config_dir / "whitelist.json"
        self.loadouts_path: Path = self.config_dir / "loadouts.json"

    def ensure_dirs(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


def set_windows_startup(enabled: bool, python_exe: Path | None = None, script_path: Path | None = None) -> tuple[bool, str]:
    """Safely toggle HKCU Run entry without requiring admin privileges."""
    if os.name != "nt":
        return False, "Windows startup registry is only supported on Windows."
    try:
        import winreg

        run_key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "HermesAssistant"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key_path, 0, winreg.KEY_ALL_ACCESS) as key:
            if enabled:
                import sys

                exe = str(python_exe or Path(sys.executable))
                main_py = str(script_path or (get_project_root() / "main.py"))
                # Prefer pythonw.exe if running from python.exe so no console flashes on startup
                exe_path = Path(exe)
                if exe_path.name.lower() == "python.exe":
                    pythonw = exe_path.with_name("pythonw.exe")
                    if pythonw.exists():
                        exe = str(pythonw)
                cmd = f'"{exe}" "{main_py}"'
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
                return True, "Startup entry enabled in HKCU."
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
                return True, "Startup entry removed from HKCU."
    except OSError as exc:
        return False, f"Failed to update Windows startup entry: {exc}"


def read_non_secret_env_file(env_path: Path) -> dict[str, str]:
    """Read ONLY non-secret JOHN_WICK_* flags if a .env file exists; never API keys."""
    allowed_keys = {"JOHN_WICK_LOG_LEVEL", "JOHN_WICK_DATA_DIR", "JOHN_WICK_HOTKEY"}
    result: dict[str, str] = {}
    if not env_path.exists():
        return result
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            k, v = stripped.split("=", 1)
            k = k.strip()
            if k in allowed_keys:
                result[k] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return result


def serialize_settings(settings: AppSettings) -> str:
    return json.dumps(settings.model_dump(mode="json"), indent=2)


def deserialize_settings(raw: str | dict[str, Any] | None) -> AppSettings:
    if not raw:
        return AppSettings()
    if isinstance(raw, str):
        data = json.loads(raw)
    else:
        data = raw
    return AppSettings.model_validate(data)

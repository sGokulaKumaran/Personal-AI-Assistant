"""Strict Pydantic v2 wire protocol (v=1) for Tauri <-> Python Sidecar communication."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


CommandName = Literal[
    "submit_text",
    "trigger_listen",
    "cancel",
    "gate_respond",
    "shutdown",
    "settings.get",
    "settings.set",
    "get_preferences",
    "set_preferences",
    "vault.status",
    "vault.set",
    "vault.clear",
    "vault.unlock",
    "vault.set_pin",
    "router.validate_automap",
    "models.status",
    "models.download",
    "mic.list",
    "mic.test",
    "calibrate.start",
    "voice.preview",
    "whitelist.list",
    "whitelist.add",
    "whitelist.remove",
    "whitelist.scan",
    "reminders.list",
    "reminders.extend",
    "reminders.cancel",
    "reminders.snooze",
    "reminders.complete",
    "loadouts.list",
    "loadouts.deploy",
    "audit.list",
    "telemetry.get",
    "weather.get",
    "web.open",
    "data.import_legacy",
    "security.set_lockdown",
    "security.set_mode",
]

EventName = Literal[
    "state",
    "mic_level",
    "tts_level",
    "partial_transcript",
    "final_transcript",
    "reply_start",
    "reply_word",
    "turn_result",
    "router_trace",
    "gate_request",
    "gate_closed",
    "reminder_due",
    "telemetry",
    "download_progress",
    "health",
    "ui_action",
    "preferences_updated",
    "error",
]


class Cmd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    id: str = Field(..., min_length=1, max_length=64)
    cmd: CommandName
    args: dict[str, Any] = Field(default_factory=dict)


class Res(BaseModel):
    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    id: str
    ok: bool
    result: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class Evt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    evt: EventName
    data: dict[str, Any] = Field(default_factory=dict)

"""Strict Pydantic v2 schemas for LLM tool calling and UI-directive control."""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class UICardType(str, Enum):
    MINIMAL_SPEECH = "minimal_speech"
    LAUNCH_CARD = "launch_card"
    COUNTDOWN_CARD = "countdown_card"
    WEB_INTEL_CARD = "web_intel_card"
    TELEMETRY_CARD = "telemetry_card"
    LOADOUT_CARD = "loadout_card"
    DEEP_ANSWER_CARD = "deep_answer_card"
    CRIMSON_SECURITY_GATE = "crimson_security_gate"


class OrbAnimationPreset(str, Enum):
    GOLD_PULSE_CALM = "gold_pulse_calm"
    TACTICAL_SWEEP = "tactical_sweep"
    CHRONO_ARC = "chrono_arc"
    RADAR_SCAN = "radar_scan"
    DEEP_SYNTHESIS = "deep_synthesis"
    CRIMSON_ALERT = "crimson_alert"


class OpenWhitelistedTargetTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["open_whitelisted_target"]
    alias_or_name: str = Field(..., min_length=1, max_length=120)
    target_type: Literal["app", "folder", "auto"] = "auto"


class RequestUnlistedPathOpenTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["request_unlisted_path_open"]
    raw_path: str = Field(..., min_length=1, max_length=500)


class RequestTrashItemTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["request_trash_item"]
    raw_path: str = Field(..., min_length=1, max_length=500)
    reason: str = Field(default="Requested by user", max_length=240)


class ScheduleReminderTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["schedule_reminder"]
    message: str = Field(..., min_length=1, max_length=240)
    duration_seconds: int | None = Field(default=None, gt=0, le=31_536_000)
    target_iso_time: str | None = Field(default=None, max_length=64)
    commute_minutes: int = Field(default=0, ge=0, le=720)
    prep_minutes: int = Field(default=0, ge=0, le=360)
    recurrence: Literal["once", "daily", "weekdays"] = "once"


class ManageRemindersTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["manage_reminders"]
    action: Literal["list", "snooze", "cancel"]
    reminder_id: int | None = Field(default=None, gt=0)
    snooze_minutes: int = Field(default=5, ge=1, le=1440)


class WebBrowseOrSearchTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["web_browse_or_search"]
    mode: Literal["open_browser", "deep_research"] = "open_browser"
    query: str = Field(default="", max_length=400)
    site_hint: str | None = Field(default=None, max_length=64)
    direct_https_url: str | None = Field(default=None, max_length=500)


class ActivateTacticalLoadoutTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["activate_tactical_loadout"]
    loadout_name: str = Field(..., min_length=1, max_length=120)


class InspectSystemOrClipboardTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_name: Literal["inspect_system_or_clipboard"]
    target: Literal["system_telemetry", "clipboard_summary"] = "system_telemetry"


ToolInvocation = Annotated[
    Union[
        OpenWhitelistedTargetTool,
        RequestUnlistedPathOpenTool,
        RequestTrashItemTool,
        ScheduleReminderTool,
        ManageRemindersTool,
        WebBrowseOrSearchTool,
        ActivateTacticalLoadoutTool,
        InspectSystemOrClipboardTool,
    ],
    Field(discriminator="tool_name"),
]


class AssistantTurnOutput(BaseModel):
    """Strict output envelope returned by every LLM tier."""

    model_config = ConfigDict(extra="forbid")

    spoken_reply: str = Field(..., min_length=1, max_length=320)
    ui_card: UICardType = UICardType.MINIMAL_SPEECH
    orb_animation: OrbAnimationPreset = OrbAnimationPreset.GOLD_PULSE_CALM
    display_markdown: str = Field(default="", max_length=4000)
    quick_actions: list[str] = Field(default_factory=list, max_length=4)
    tool_call: ToolInvocation | None = None


_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


def parse_assistant_output(raw_text: str) -> AssistantTurnOutput:
    """Parse and strictly validate LLM JSON output, stripping accidental markdown fences."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()

    # If a model added prose before/after the JSON object, extract outer {...}
    if not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    data = json.loads(cleaned)
    return AssistantTurnOutput.model_validate(data)

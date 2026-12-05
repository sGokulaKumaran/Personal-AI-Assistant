"""Deterministic zero-latency Complexity & Intent Classifier for 3-tier model routing."""

from __future__ import annotations

import re
from enum import Enum


class RouteTier(str, Enum):
    REFLEX = "reflex"
    BALANCED = "balanced"
    HIGH_TABLE = "high_table"


_QUICK_OVERRIDE_RE = re.compile(r"^\s*(quick|fast|instantly|short)\b[:,\s-]*", re.IGNORECASE)
_DEEP_OVERRIDE_RE = re.compile(
    r"\b(deep|think deeply|research|analyze|analyse|compare|architect|explain in detail|comprehensive|write a|creative|pros and cons)\b",
    re.IGNORECASE,
)
_GREETING_RE = re.compile(
    r"^\s*(hey|hi|hello|yo|good morning|good evening|status|ping|thanks|thank you|bye|goodbye)(\s+(hermes|john|wick|john wick))?[!.\s]*$",
    re.IGNORECASE,
)
_SIMPLE_OPENER_RE = re.compile(
    r"^\s*(open|launch|start|run)\s+(the\s+)?[a-z0-9 _.-]{1,40}\s*(folder|app|software)?\s*$",
    re.IGNORECASE,
)
_SIMPLE_TIMER_RE = re.compile(
    r"^\s*(set\s+(a\s+)?)?(timer|reminder|remind me)\s+in\s+\d+\s*(s|sec|seconds?|m|min|minutes?|h|hr|hours?)\b",
    re.IGNORECASE,
)
_DEPARTURE_RE = re.compile(
    r"\b(arrive|leave|drive|commute|traffic|get home|head home|departure)\b",
    re.IGNORECASE,
)
_WEB_OPEN_RE = re.compile(
    r"\b(open|go to|browse)\s+(youtube|google|github|reddit|wikipedia|stackoverflow|https?://|[a-z0-9-]+\.(com|org|io|dev|net))\b",
    re.IGNORECASE,
)
_TELEMETRY_RE = re.compile(
    r"\b(battery|cpu|ram|memory|disk|system health|telemetry|loadout|activate)\b",
    re.IGNORECASE,
)
_CLIPBOARD_RE = re.compile(r"\b(clipboard|copied|what i copied|paste)\b", re.IGNORECASE)


class ComplexityClassifier:
    """Classifies user utterances into REFLEX, BALANCED, or HIGH_TABLE tiers."""

    @classmethod
    def classify(cls, utterance: str, *, has_followup_context: bool = False) -> RouteTier:
        text = (utterance or "").strip()
        if not text:
            return RouteTier.REFLEX

        # 1. Explicit voice override cues take top priority
        if _QUICK_OVERRIDE_RE.match(text):
            return RouteTier.REFLEX
        if _DEEP_OVERRIDE_RE.search(text):
            return RouteTier.HIGH_TABLE

        # 2. Ultra-fast reflex patterns (greetings, local single-target launch, simple timer, telemetry)
        if _GREETING_RE.match(text):
            return RouteTier.REFLEX
        if _WEB_OPEN_RE.search(text):
            return RouteTier.BALANCED
        if _SIMPLE_OPENER_RE.match(text) and "search" not in text.lower():
            return RouteTier.REFLEX
        if _SIMPLE_TIMER_RE.match(text) and not _DEPARTURE_RE.search(text):
            return RouteTier.REFLEX
        if _TELEMETRY_RE.search(text) and len(text.split()) <= 10:
            return RouteTier.REFLEX

        # 3. High-Table deep reasoning for multi-clause web search/synthesis, long creative or technical asks
        lower = text.lower()
        if ("search" in lower or "find" in lower or "look up" in lower) and (
            "tell me" in lower
            or "best" in lower
            or "summarize" in lower
            or "why" in lower
            or "how" in lower
            or len(text.split()) >= 11
        ):
            return RouteTier.HIGH_TABLE

        if len(text.split()) >= 22 or "?" in text and len(text.split()) >= 12:
            return RouteTier.HIGH_TABLE

        # 4. Balanced tier for departure calculations, site-specific web launches, clipboard, follow-ups
        if _DEPARTURE_RE.search(text) or _WEB_OPEN_RE.search(text) or _CLIPBOARD_RE.search(text):
            return RouteTier.BALANCED
        if has_followup_context:
            return RouteTier.BALANCED

        # Default short conversational queries to Balanced
        return RouteTier.BALANCED if len(text.split()) > 5 else RouteTier.REFLEX

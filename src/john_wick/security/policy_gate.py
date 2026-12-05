"""Central Security Policy Gate enforcing Critical Kill-Switches and Confirmation Routing."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

from john_wick.config import CriticalKillSwitches
from john_wick.security.path_guard import is_within_allowed_roots, sanitize_and_validate_path


class GateDecision(str, Enum):
    ALLOW_IMMEDIATE = "allow_immediate"
    REQUIRE_MOUSE_CONFIRMATION = "require_mouse_confirmation"
    HARD_DENY = "hard_deny"


@dataclass(frozen=True)
class PolicyEvaluation:
    decision: GateDecision
    resolved_target: str
    reason: str
    risk_level: str  # "LOW", "MEDIUM", "HIGH", "CRITICAL"
    action_type: str


@dataclass(frozen=True)
class ConfirmationReceipt:
    """In-memory token minted strictly by MouseOnlyConfirmButton after physical click."""

    nonce: str
    action_type: str
    resolved_target: str
    issued_at: float
    expires_at: float

    def is_valid_for(self, action_type: str, resolved_target: str) -> bool:
        now = time.monotonic()
        return (
            bool(self.nonce)
            and self.action_type == action_type
            and self.resolved_target == resolved_target
            and now <= self.expires_at
        )

    @classmethod
    def mint(cls, action_type: str, resolved_target: str, ttl_seconds: float = 30.0) -> "ConfirmationReceipt":
        now = time.monotonic()
        return cls(
            nonce=secrets.token_urlsafe(24),
            action_type=action_type,
            resolved_target=resolved_target,
            issued_at=now,
            expires_at=now + ttl_seconds,
        )


class SecurityPolicyGate:
    """Deterministic code-enforced security gate. Never bypassed by LLM prompts."""

    def __init__(self, vault_path: Path, db_path: Path) -> None:
        self._protected_app_files = (vault_path.resolve(strict=False), db_path.resolve(strict=False))

    def evaluate_whitelisted_launch(
        self,
        switches: CriticalKillSwitches,
        resolved_whitelisted_path: Path,
        allowed_roots: Iterable[Path],
        is_app: bool = False,
    ) -> PolicyEvaluation:
        if switches.master_lockdown:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(resolved_whitelisted_path),
                "Blocked by Excommunicado Master Lockdown.",
                "CRITICAL",
                "launch_whitelisted",
            )
        if not switches.allow_whitelisted_launch:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(resolved_whitelisted_path),
                "Blocked by Critical Kill-Switch: Whitelisted App/Folder Launch is disabled.",
                "HIGH",
                "launch_whitelisted",
            )

        safety = sanitize_and_validate_path(
            str(resolved_whitelisted_path),
            allowed_roots=allowed_roots,
            extra_protected_paths=self._protected_app_files,
            require_within_roots=not is_app,
        )
        if not safety.is_valid or safety.resolved_path is None:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(resolved_whitelisted_path),
                f"Blocked by Path Guard: {safety.reason}",
                "CRITICAL",
                "launch_whitelisted",
            )

        return PolicyEvaluation(
            GateDecision.ALLOW_IMMEDIATE,
            str(safety.resolved_path),
            "Approved whitelisted target.",
            "LOW",
            "launch_whitelisted",
        )

    def evaluate_unlisted_path_open(
        self,
        switches: CriticalKillSwitches,
        raw_path: str,
        allowed_roots: Iterable[Path],
    ) -> PolicyEvaluation:
        if switches.master_lockdown:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_path,
                "Blocked by Excommunicado Master Lockdown.",
                "CRITICAL",
                "open_unlisted_path",
            )

        safety = sanitize_and_validate_path(
            raw_path,
            allowed_roots=allowed_roots,
            extra_protected_paths=self._protected_app_files,
            require_within_roots=False,
        )
        if not safety.is_valid or safety.resolved_path is None:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_path,
                f"Blocked by Path Guard: {safety.reason}",
                "CRITICAL",
                "open_unlisted_path",
            )

        # Never expose vault/db files directly
        if any(
            safety.resolved_path == p or safety.resolved_path.is_relative_to(p)
            for p in self._protected_app_files
        ):
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(safety.resolved_path),
                "Direct access to encrypted Vault or database files is prohibited.",
                "CRITICAL",
                "open_unlisted_path",
            )

        if not switches.allow_non_whitelisted_gate:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(safety.resolved_path),
                "Blocked by Critical Kill-Switch: Non-whitelisted path requests are disabled.",
                "HIGH",
                "open_unlisted_path",
            )

        return PolicyEvaluation(
            GateDecision.REQUIRE_MOUSE_CONFIRMATION,
            str(safety.resolved_path),
            "Target is not in whitelist. Explicit mouse confirmation required.",
            "HIGH",
            "open_unlisted_path",
        )

    def evaluate_trash_request(
        self,
        switches: CriticalKillSwitches,
        raw_path: str,
        allowed_roots: Iterable[Path],
    ) -> PolicyEvaluation:
        if switches.master_lockdown:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_path,
                "Blocked by Excommunicado Master Lockdown.",
                "CRITICAL",
                "trash_item",
            )

        safety = sanitize_and_validate_path(
            raw_path,
            allowed_roots=allowed_roots,
            extra_protected_paths=self._protected_app_files,
            require_within_roots=False,
        )
        if not safety.is_valid or safety.resolved_path is None:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_path,
                f"Blocked by Path Guard: {safety.reason}",
                "CRITICAL",
                "trash_item",
            )

        # Unconditional lock on Windows OS folders, Vault, and DB even if switch is ON
        if safety.is_protected_system_path:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(safety.resolved_path),
                "Critical system and security vault paths cannot be deleted or trashed.",
                "CRITICAL",
                "trash_item",
            )

        # Hard lock if Kill-Switch is OFF (default state)
        if not switches.allow_recycle_bin_delete:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                str(safety.resolved_path),
                "Blocked by Critical Kill-Switch: File/Folder Trash Deletion is disabled in Settings.",
                "CRITICAL",
                "trash_item",
            )

        # Even if enabled, NEVER auto-delete — force Mouse-Only Confirmation Gate
        within_roots = is_within_allowed_roots(safety.resolved_path, allowed_roots)
        risk = "HIGH" if within_roots else "CRITICAL"
        return PolicyEvaluation(
            GateDecision.REQUIRE_MOUSE_CONFIRMATION,
            str(safety.resolved_path),
            "Destructive action (Move to Recycle Bin) requires physical mouse confirmation.",
            risk,
            "trash_item",
        )

    def evaluate_https_url(
        self,
        switches: CriticalKillSwitches,
        raw_url: str,
    ) -> PolicyEvaluation:
        if switches.master_lockdown:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_url,
                "Blocked by Excommunicado Master Lockdown.",
                "CRITICAL",
                "web_open",
            )
        if not switches.allow_web_browsing:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                raw_url,
                "Blocked by Critical Kill-Switch: Web Browsing & Search is disabled.",
                "HIGH",
                "web_open",
            )

        cleaned = (raw_url or "").strip()
        parsed = urlparse(cleaned)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                cleaned,
                f"Blocked unsafe URL scheme '{parsed.scheme or 'none'}'. Only https:// URLs are permitted.",
                "HIGH",
                "web_open",
            )
        # Disallow credentials embedded in URL (user:pass@host)
        if parsed.username or parsed.password:
            return PolicyEvaluation(
                GateDecision.HARD_DENY,
                cleaned,
                "Blocked URL containing embedded credentials.",
                "HIGH",
                "web_open",
            )
        return PolicyEvaluation(
            GateDecision.ALLOW_IMMEDIATE,
            cleaned,
            "Verified https:// URL.",
            "LOW",
            "web_open",
        )

"""Tests for Windows DPAPI + AES-256-GCM vault, log redaction, path guard, and kill-switches."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from john_wick.config import CriticalKillSwitches
from john_wick.logging_setup import redact_text
from john_wick.security.path_guard import sanitize_and_validate_path
from john_wick.security.policy_gate import GateDecision, SecurityPolicyGate
from john_wick.security.vault import EncryptedVault, VaultError, VaultLockedError


def test_vault_dpapi_aes_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    vault_path = tmp_path / "vault.enc"
    vault = EncryptedVault(vault_path)
    vault.set_secret("gemini", "AIzaSyDummyTestKey1234567890")
    vault.set_secret("groq", "gsk_DummyGroqSecretKey1234567890")

    raw_file = vault_path.read_text(encoding="utf-8")
    assert "AIzaSyDummyTestKey" not in raw_file
    assert "gsk_DummyGroqSecretKey" not in raw_file

    # Re-open fresh instance from disk
    reopened = EncryptedVault(vault_path)
    assert reopened.get_secret("gemini") == "AIzaSyDummyTestKey1234567890"
    assert reopened.get_secret("groq") == "gsk_DummyGroqSecretKey1234567890"
    assert reopened.mask_secret("gemini") == "AIza...7890"

    # Tamper ciphertext and verify AES-GCM rejects it
    envelope = json.loads(raw_file)
    envelope["ciphertext"] = "AAAA" + envelope["ciphertext"][4:]
    vault_path.write_text(json.dumps(envelope), encoding="utf-8")
    tampered = EncryptedVault(vault_path)
    with pytest.raises(VaultError):
        tampered.get_secret("gemini")


def test_vault_optional_pin_lock_and_env_ignored(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaShouldBeCompletelyIgnored12345")
    vault = EncryptedVault(tmp_path / "vault.enc")
    assert vault.get_secret("gemini") is None

    vault.set_secret("gemini", "AIzaActualEncryptedKey12345")
    vault.set_pin("1964")
    vault.lock_ui()

    assert vault.is_ui_unlocked is False
    with pytest.raises(VaultLockedError):
        vault.set_secret("groq", "gsk_ShouldFailWhileLocked12345")

    assert vault.unlock_with_pin("0000") is False
    assert vault.unlock_with_pin("1964") is True
    vault.set_secret("groq", "gsk_UnlockedWorks1234567890")
    assert vault.get_secret("groq") == "gsk_UnlockedWorks1234567890"


def test_log_secret_redaction() -> None:
    sample = "Failed calling Gemini with AIzaSyRealSecretKey999999999 and custom_tok"
    redacted = redact_text(sample, active_secrets=["custom_tok"])
    assert "AIzaSyRealSecretKey999999999" not in redacted
    assert "custom_tok" not in redacted
    assert "[REDACTED_SECRET]" in redacted


def test_path_guard_blocks_traversal_unc_and_dos_devices(tmp_path: Path) -> None:
    allowed = [tmp_path / "workspace"]
    allowed[0].mkdir()

    # Traversal out of allowed root
    res = sanitize_and_validate_path(
        str(allowed[0] / ".." / ".." / "Windows" / "System32" / "cmd.exe"),
        allowed_roots=allowed,
        require_within_roots=True,
    )
    assert res.is_valid is False

    # UNC & Windows device namespaces
    assert sanitize_and_validate_path(r"\\evil-server\share\payload.exe").is_valid is False
    assert sanitize_and_validate_path(r"\\.\PhysicalDrive0").is_valid is False
    assert sanitize_and_validate_path(r"C:\Temp\CON.txt").is_valid is False
    assert sanitize_and_validate_path("C:\\Temp\\bad|cmd.txt").is_valid is False


def test_policy_gate_kill_switches_and_https_enforcement(tmp_path: Path) -> None:
    gate = SecurityPolicyGate(tmp_path / "vault.enc", tmp_path / "jw.db")
    target = tmp_path / "temp_item.txt"
    target.write_text("hi", encoding="utf-8")

    # Default kill-switch: allow_recycle_bin_delete is False -> HARD_DENY
    default_sw = CriticalKillSwitches()
    assert default_sw.allow_recycle_bin_delete is False
    ev_default = gate.evaluate_trash_request(default_sw, str(target), [tmp_path])
    assert ev_default.decision == GateDecision.HARD_DENY

    # When enabled -> still NEVER immediate, MUST require mouse confirmation
    enabled_sw = CriticalKillSwitches(allow_recycle_bin_delete=True)
    ev_armed = gate.evaluate_trash_request(enabled_sw, str(target), [tmp_path])
    assert ev_armed.decision == GateDecision.REQUIRE_MOUSE_CONFIRMATION

    # System & vault paths are unconditionally HARD_DENY even when trash switch is ON
    ev_vault = gate.evaluate_trash_request(enabled_sw, str(tmp_path / "vault.enc"), [tmp_path])
    assert ev_vault.decision == GateDecision.HARD_DENY

    windir = os.environ.get("WINDIR", r"C:\Windows")
    ev_win = gate.evaluate_trash_request(enabled_sw, str(Path(windir) / "System32"), [tmp_path])
    assert ev_win.decision == GateDecision.HARD_DENY

    # Strict https:// enforcement
    assert gate.evaluate_https_url(default_sw, "https://github.com").decision == GateDecision.ALLOW_IMMEDIATE
    assert gate.evaluate_https_url(default_sw, "file:///C:/Windows/System32").decision == GateDecision.HARD_DENY
    assert gate.evaluate_https_url(default_sw, "javascript:alert(1)").decision == GateDecision.HARD_DENY
    assert gate.evaluate_https_url(default_sw, "http://insecure.example.com").decision == GateDecision.HARD_DENY

    # Master lockdown blocks everything
    locked_sw = CriticalKillSwitches(master_lockdown=True, allow_recycle_bin_delete=True)
    assert gate.evaluate_https_url(locked_sw, "https://github.com").decision == GateDecision.HARD_DENY
    assert gate.evaluate_unlisted_path_open(locked_sw, str(target), [tmp_path]).decision == GateDecision.HARD_DENY

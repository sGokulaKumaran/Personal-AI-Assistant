"""Security subsystem: DPAPI + AES-256-GCM vault, path canonicalization, and policy gate."""

from john_wick.security.path_guard import PathSafetyResult, sanitize_and_validate_path
from john_wick.security.policy_gate import (
    ConfirmationReceipt,
    GateDecision,
    PolicyEvaluation,
    SecurityPolicyGate,
)
from john_wick.security.vault import EncryptedVault, VaultError, VaultLockedError

__all__ = [
    "ConfirmationReceipt",
    "EncryptedVault",
    "GateDecision",
    "PathSafetyResult",
    "PolicyEvaluation",
    "SecurityPolicyGate",
    "VaultError",
    "VaultLockedError",
    "sanitize_and_validate_path",
]

"""Server-side Confirmation Gate Broker enforcing single-use nonces, role lock, and 500ms arming."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass

from john_wick.security.policy_gate import ConfirmationReceipt, PolicyEvaluation
from john_wick.server.event_bus import EventBus


@dataclass
class _PendingGate:
    evaluation: PolicyEvaluation
    title: str
    nonce: str
    issued_at: float
    done: threading.Event
    receipt: ConfirmationReceipt | None = None


class GateBroker:
    """Blocks agent tool execution until the isolated Gate window responds or 30s expires."""

    def __init__(self, event_bus: EventBus, *, arm_delay_s: float = 0.5, timeout_s: float = 30.0) -> None:
        self._bus = event_bus
        self._arm_delay_s = arm_delay_s
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._pending: dict[str, _PendingGate] = {}

    def get_active_request(self) -> dict | None:
        """Return currently pending gate payload so newly opened GateWindow receives it."""
        with self._lock:
            for entry in self._pending.values():
                elapsed = time.monotonic() - entry.issued_at
                rem_arm = max(0, int((self._arm_delay_s - elapsed) * 1000))
                rem_ttl = max(1, int(self._timeout_s - elapsed))
                return {
                    "nonce": entry.nonce,
                    "title": entry.title,
                    "target": entry.evaluation.resolved_target,
                    "risk": entry.evaluation.risk_level,
                    "reason": entry.evaluation.reason,
                    "action_type": entry.evaluation.action_type,
                    "arm_delay_ms": rem_arm,
                    "timeout_s": rem_ttl,
                }
        return None

    def request(self, evaluation: PolicyEvaluation, title: str) -> ConfirmationReceipt | None:
        nonce = secrets.token_urlsafe(24)
        entry = _PendingGate(
            evaluation=evaluation,
            title=title,
            nonce=nonce,
            issued_at=time.monotonic(),
            done=threading.Event(),
        )
        with self._lock:
            self._pending[nonce] = entry

        self._bus.publish(
            "gate_request",
            {
                "nonce": nonce,
                "title": title,
                "target": evaluation.resolved_target,
                "risk": evaluation.risk_level,
                "reason": evaluation.reason,
                "action_type": evaluation.action_type,
                "arm_delay_ms": int(self._arm_delay_s * 1000),
                "timeout_s": int(self._timeout_s),
            },
        )

        entry.done.wait(timeout=self._timeout_s)

        with self._lock:
            self._pending.pop(nonce, None)

        self._bus.publish("gate_closed", {"nonce": nonce})
        return entry.receipt

    def respond(self, *, nonce: str, approve: bool, client_role: str) -> tuple[bool, str]:
        """Accepts response ONLY from the 'gate' role, strictly after arming delay."""
        if client_role != "gate":
            return False, "Unauthorized role: only the isolated gate window may respond."

        with self._lock:
            entry = self._pending.get(nonce)
            if entry is None:
                return False, "Unknown or expired confirmation nonce."

            if not approve:
                entry.receipt = None
                entry.done.set()
                return True, "Denied."

            elapsed = time.monotonic() - entry.issued_at
            if elapsed < self._arm_delay_s:
                return False, f"Arming guard active ({int((self._arm_delay_s - elapsed) * 1000)}ms remaining)."

            entry.receipt = ConfirmationReceipt.mint(
                entry.evaluation.action_type,
                entry.evaluation.resolved_target,
            )
            entry.done.set()
            return True, "Approved."

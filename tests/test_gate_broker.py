"""Tests for server-side GateBroker: 500ms arming check, role isolation, single-use nonce, timeout."""

from __future__ import annotations

import threading
import time

from john_wick.security.policy_gate import GateDecision, PolicyEvaluation
from john_wick.server.event_bus import EventBus
from john_wick.server.gate_broker import GateBroker


def _eval() -> PolicyEvaluation:
    return PolicyEvaluation(
        decision=GateDecision.REQUIRE_MOUSE_CONFIRMATION,
        resolved_target=r"C:\Users\gokul\Documents\secret_dir",
        reason="Confirmation required",
        risk_level="CRITICAL",
        action_type="trash_item",
    )


def test_gate_broker_arming_role_and_single_use() -> None:
    bus = EventBus()
    events: list[tuple[str, dict]] = []
    bus.add_local_listener(lambda name, data: events.append((name, data)))
    broker = GateBroker(bus, arm_delay_s=0.3, timeout_s=5.0)

    result_box = {}

    def _requester():
        result_box["receipt"] = broker.request(_eval(), "Delete Folder")

    t = threading.Thread(target=_requester, daemon=True)
    t.start()

    # Wait until gate_request is published
    deadline = time.monotonic() + 2.0
    while not any(e[0] == "gate_request" for e in events) and time.monotonic() < deadline:
        time.sleep(0.01)

    nonce = next(d["nonce"] for name, d in events if name == "gate_request")

    # 1. Non-gate role is rejected
    ok_role, _ = broker.respond(nonce=nonce, approve=True, client_role="hud")
    assert ok_role is False

    # 2. Premature approval (< 300ms arming) is rejected
    ok_early, _ = broker.respond(nonce=nonce, approve=True, client_role="gate")
    assert ok_early is False

    # 3. Wait past arming delay, then approve from 'gate' role -> succeeds
    time.sleep(0.35)
    ok_good, _ = broker.respond(nonce=nonce, approve=True, client_role="gate")
    assert ok_good is True
    t.join(timeout=2.0)

    receipt = result_box.get("receipt")
    assert receipt is not None
    assert receipt.is_valid_for("trash_item", r"C:\Users\gokul\Documents\secret_dir")

    # 4. Nonce is single-use: replaying it fails
    ok_replay, _ = broker.respond(nonce=nonce, approve=True, client_role="gate")
    assert ok_replay is False


def test_gate_broker_timeout_returns_none() -> None:
    bus = EventBus()
    broker = GateBroker(bus, arm_delay_s=0.1, timeout_s=0.15)
    receipt = broker.request(_eval(), "Delete Folder")
    assert receipt is None

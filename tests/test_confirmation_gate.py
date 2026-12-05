"""pytest-qt hardening tests proving CrimsonConfirmationDialog blocks keyboard & premature clicks."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from john_wick.security.policy_gate import GateDecision, PolicyEvaluation
from john_wick.ui.confirmation_dialog import CrimsonConfirmationDialog


def _sample_eval() -> PolicyEvaluation:
    return PolicyEvaluation(
        decision=GateDecision.REQUIRE_MOUSE_CONFIRMATION,
        resolved_target=r"C:\Users\gokul\Documents\sensitive_target",
        reason="Destructive action requires physical mouse confirmation.",
        risk_level="CRITICAL",
        action_type="trash_item",
    )


def test_confirmation_dialog_blocks_keyboard_and_programmatic_clicks(qtbot) -> None:
    dlg = CrimsonConfirmationDialog(_sample_eval(), "Move Folder to Recycle Bin", arm_delay_ms=120)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)

    # Exact target path must be visibly displayed in the dialog
    assert r"C:\Users\gokul\Documents\sensitive_target" in dlg.target_path_label.text()

    # Wait past arming delay so we prove keyboard is blocked even when armed
    qtbot.wait(180)
    assert dlg.confirm_btn.is_armed is True

    # Enter, Return, and Space must NEVER accept the dialog
    qtbot.keyClick(dlg, Qt.Key.Key_Return)
    qtbot.keyClick(dlg, Qt.Key.Key_Enter)
    qtbot.keyClick(dlg, Qt.Key.Key_Space)
    qtbot.keyClick(dlg.confirm_btn, Qt.Key.Key_Space)
    qtbot.keyClick(dlg.confirm_btn, Qt.Key.Key_Return)
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert dlg.receipt is None

    # Programmatic QPushButton.click() must NOT mint a receipt or accept
    dlg.confirm_btn.click()
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert dlg.receipt is None

    # Escape MUST safely reject
    qtbot.keyClick(dlg, Qt.Key.Key_Escape)
    assert dlg.result() == QDialog.DialogCode.Rejected
    assert dlg.receipt is None


def test_confirmation_dialog_blocks_premature_click_and_accepts_armed_mouse_click(qtbot) -> None:
    dlg = CrimsonConfirmationDialog(_sample_eval(), "Open Non-Whitelisted Path", arm_delay_ms=250)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)

    # Premature click during 250ms arming guard must NOT approve
    assert dlg.confirm_btn.is_armed is False
    qtbot.mouseClick(dlg.confirm_btn, Qt.MouseButton.LeftButton)
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert dlg.receipt is None

    # Wait for arming timer to complete, then physically click Confirm with mouse
    qtbot.wait(320)
    assert dlg.confirm_btn.is_armed is True
    qtbot.mouseClick(dlg.confirm_btn, Qt.MouseButton.LeftButton)
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.receipt is not None
    assert dlg.receipt.is_valid_for("trash_item", r"C:\Users\gokul\Documents\sensitive_target")

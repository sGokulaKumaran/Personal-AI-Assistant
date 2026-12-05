"""Hardened Mouse-Only Crimson Confirmation Gate ("Continental Security Protocol").

SECURITY INVARIANTS ENFORCED IN CODE:
1. Enter / Return / Space / Alt mnemonics NEVER trigger confirmation.
2. Programmatic `.click()` on the Confirm button does NOT confirm.
3. Requires physical left-button mouse press + release inside the Confirm button
   strictly AFTER the 500ms anti-misclick arming window expires.
4. Escape or auto-timeout closes as Rejected (DENIED).
5. Approval mints an in-memory `ConfirmationReceipt` bound to the exact target path.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from john_wick.security.policy_gate import ConfirmationReceipt, PolicyEvaluation


class MouseOnlyConfirmButton(QPushButton):
    """PushButton that strictly rejects keyboard activation and programmatic clicks."""

    mouse_confirmed = Signal()

    def __init__(self, arm_delay_ms: int = 500, parent: QWidget | None = None) -> None:
        super().__init__("ARMING...", parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setDefault(False)
        self.setAutoDefault(False)
        self._arm_delay_ms = max(0, arm_delay_ms)
        self._armed_at = time.monotonic() + (self._arm_delay_ms / 1000.0)
        self._press_inside = False
        self.setEnabled(self._arm_delay_ms == 0)

        self._style_arming()
        if self._arm_delay_ms > 0:
            QTimer.singleShot(self._arm_delay_ms, self._mark_armed)
        else:
            self._mark_armed()

    def _style_arming(self) -> None:
        self.setStyleSheet(
            """
            QPushButton {
                background-color: #2A0A0E;
                border: 1px solid #7F1D1D;
                color: #9CA3AF;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: 700;
            }
            """
        )

    def _mark_armed(self) -> None:
        self.setEnabled(True)
        self.setText("AUTHORIZE (MOUSE CLICK ONLY)")
        self.setStyleSheet(
            """
            QPushButton {
                background-color: #7F1D1D;
                border: 1px solid #EF4444;
                color: #FFFFFF;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #991B1B;
                border-color: #FCA5A5;
            }
            """
        )

    @property
    def is_armed(self) -> bool:
        return time.monotonic() >= self._armed_at and self.isEnabled()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        event.ignore()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        event.ignore()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            self.is_armed
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self._press_inside = True
        else:
            self._press_inside = False
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        was_pressed = self._press_inside
        self._press_inside = False
        if (
            was_pressed
            and self.is_armed
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.mouse_confirmed.emit()
        super().mouseReleaseEvent(event)


class _KeyboardHardeningFilter(QObject):
    """Blocks Return/Enter/Space and Alt-shortcut activation across the confirmation dialog."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride):
            if isinstance(event, QKeyEvent):
                if event.key() in (
                    Qt.Key.Key_Return,
                    Qt.Key.Key_Enter,
                    Qt.Key.Key_Space,
                ) or bool(event.modifiers() & Qt.KeyboardModifier.AltModifier):
                    event.ignore()
                    return True
        return super().eventFilter(watched, event)


class CrimsonConfirmationDialog(QDialog):
    """High-Security Crimson Gate displaying exact target path in red; mouse click required."""

    def __init__(
        self,
        evaluation: PolicyEvaluation,
        action_title: str,
        *,
        arm_delay_ms: int = 500,
        timeout_seconds: int = 30,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._evaluation = evaluation
        self._receipt: ConfirmationReceipt | None = None
        self._remaining_s = timeout_seconds

        self.setWindowTitle("CONTINENTAL SECURITY PROTOCOL")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0D090A;
                border: 2px solid #DC2626;
                border-radius: 12px;
            }
            """
        )

        self._kbd_filter = _KeyboardHardeningFilter(self)
        self.installEventFilter(self._kbd_filter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        badge = QLabel(f"SECURITY CLEARANCE // RISK {evaluation.risk_level}")
        badge.setStyleSheet(
            "color: #FCA5A5; background-color: #3B0D12; border: 1px solid #DC2626; "
            "border-radius: 4px; padding: 3px 8px; font-weight: 700; font-size: 11px;"
        )
        self._ttl_label = QLabel(f"Auto-deny in {self._remaining_s}s")
        self._ttl_label.setStyleSheet("color: #9CA3AF; font-family: 'Consolas', monospace; font-size: 11px;")
        hdr.addWidget(badge)
        hdr.addStretch()
        hdr.addWidget(self._ttl_label)
        layout.addLayout(hdr)

        title_lbl = QLabel(action_title)
        title_lbl.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 700;")
        layout.addWidget(title_lbl)

        reason_lbl = QLabel(evaluation.reason)
        reason_lbl.setWordWrap(True)
        reason_lbl.setStyleSheet("color: #D1D5DB; font-size: 12px;")
        layout.addWidget(reason_lbl)

        # Exact target path displayed prominently in RED
        path_box = QFrame()
        path_box.setStyleSheet(
            "background-color: #240A0D; border: 1px solid #EF4444; border-radius: 8px;"
        )
        path_layout = QVBoxLayout(path_box)
        path_layout.setContentsMargins(12, 10, 12, 10)
        path_caption = QLabel("EXACT TARGET PATH:")
        path_caption.setStyleSheet("color: #FCA5A5; font-size: 10px; font-weight: 700; border: none;")
        self.target_path_label = QLabel(evaluation.resolved_target)
        self.target_path_label.setWordWrap(True)
        self.target_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.target_path_label.setStyleSheet(
            "color: #EF4444; font-family: 'Consolas', monospace; font-size: 13px; font-weight: 700; border: none;"
        )
        path_layout.addWidget(path_caption)
        path_layout.addWidget(self.target_path_label)
        layout.addWidget(path_box)

        note_lbl = QLabel(
            "Keyboard approval (Enter / Space) is physically disabled. Click AUTHORIZE with your mouse to proceed, or press Esc to abort."
        )
        note_lbl.setWordWrap(True)
        note_lbl.setStyleSheet("color: #9CA3AF; font-size: 11px;")
        layout.addWidget(note_lbl)

        # Action row
        btn_row = QHBoxLayout()
        self.cancel_btn = QPushButton("ABORT (ESC)")
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.setDefault(False)
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #181B21;
                border: 1px solid #374151;
                color: #E5E7EB;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: 600;
            }
            QPushButton:hover {
                border-color: #9CA3AF;
            }
            """
        )
        self.cancel_btn.clicked.connect(self.reject)

        self.confirm_btn = MouseOnlyConfirmButton(arm_delay_ms=arm_delay_ms, parent=self)
        self.confirm_btn.mouse_confirmed.connect(self._on_mouse_confirmed)

        self.cancel_btn.installEventFilter(self._kbd_filter)
        self.confirm_btn.installEventFilter(self._kbd_filter)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.confirm_btn)
        layout.addLayout(btn_row)

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_timeout)
        self._countdown_timer.start()

    @property
    def receipt(self) -> ConfirmationReceipt | None:
        return self._receipt

    def _tick_timeout(self) -> None:
        self._remaining_s -= 1
        if self._remaining_s <= 0:
            self._countdown_timer.stop()
            self.reject()
        else:
            self._ttl_label.setText(f"Auto-deny in {self._remaining_s}s")

    def _on_mouse_confirmed(self) -> None:
        self._countdown_timer.stop()
        self._receipt = ConfirmationReceipt.mint(
            self._evaluation.action_type,
            self._evaluation.resolved_target,
        )
        self.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._countdown_timer.stop()
            self.reject()
            return
        # Explicitly swallow Enter / Return / Space / all other keys without calling super()
        event.ignore()

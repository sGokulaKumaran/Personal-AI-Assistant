"""Floating Top-Center Spotlight Overlay UI ("The Continental HUD") with morphing cards."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QPropertyAnimation, QEasingCurve, Qt, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from john_wick.config import AppSettings, OverlayAnchor
from john_wick.core.agent import TurnExecutionResult
from john_wick.core.schemas import OrbAnimationPreset, UICardType
from john_wick.storage.reminder_store import ReminderStore
from john_wick.ui.cards import build_card_for_turn
from john_wick.ui.orb_widget import ContinentalOrbWidget


class OverlayWindow(QWidget):
    """Frameless obsidian floating HUD anchored Top-Center (draggable with saved position)."""

    text_submitted = Signal(str)
    mic_clicked = Signal()
    settings_requested = Signal()
    position_changed = Signal(int, int)

    def __init__(
        self,
        *,
        reminder_store: ReminderStore,
        settings_supplier: Callable[[], AppSettings],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._reminder_store = reminder_store
        self._get_settings = settings_supplier
        self._drag_offset: QPoint | None = None
        self._current_card_widget: QWidget | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(480)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self._shell = QFrame()
        self._shell.setStyleSheet(
            """
            QFrame#OverlayShell {
                background-color: rgba(10, 11, 13, 238);
                border: 1px solid #2D3139;
                border-radius: 16px;
            }
            """
        )
        self._shell.setObjectName("OverlayShell")
        shell_layout = QVBoxLayout(self._shell)
        shell_layout.setContentsMargins(14, 10, 14, 12)
        shell_layout.setSpacing(8)

        # Top header / status bar
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        self.brand_lbl = QLabel("JOHN WICK // CONTINENTAL")
        self.brand_lbl.setStyleSheet(
            "color: #D4AF37; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
        )
        self.tier_badge = QLabel("STANDBY")
        self.tier_badge.setStyleSheet(
            "color: #9CA3AF; background-color: #181B21; border: 1px solid #26282E; "
            "border-radius: 4px; padding: 2px 7px; font-family: 'Consolas', monospace; font-size: 10px;"
        )

        self.type_toggle_btn = QPushButton("Type")
        self.type_toggle_btn.setFixedHeight(24)
        self.type_toggle_btn.setStyleSheet("font-size: 11px; padding: 2px 8px;")
        self.type_toggle_btn.clicked.connect(self._toggle_text_input)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setFixedSize(26, 24)
        self.settings_btn.setToolTip("Open Continental Control Room (Settings)")
        self.settings_btn.clicked.connect(self.settings_requested.emit)

        self.hide_btn = QPushButton("✕")
        self.hide_btn.setFixedSize(26, 24)
        self.hide_btn.setToolTip("Hide to System Tray")
        self.hide_btn.clicked.connect(self.hide)

        hdr.addWidget(self.brand_lbl)
        hdr.addWidget(self.tier_badge)
        hdr.addStretch()
        hdr.addWidget(self.type_toggle_btn)
        hdr.addWidget(self.settings_btn)
        hdr.addWidget(self.hide_btn)
        shell_layout.addLayout(hdr)

        # Primary capsule row: Voice Orb + Live Transcript/Reply + Speak button
        core_row = QHBoxLayout()
        core_row.setSpacing(12)
        self.orb = ContinentalOrbWidget(size=66)
        core_row.addWidget(self.orb)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.status_lbl = QLabel("Say \"Hey John\" or \"Hey Wick\"")
        self.status_lbl.setStyleSheet("color: #9CA3AF; font-size: 11px; font-weight: 600;")
        self.transcript_lbl = QLabel("Standing by.")
        self.transcript_lbl.setWordWrap(True)
        self.transcript_lbl.setStyleSheet("color: #F3F4F6; font-size: 13px; font-weight: 600;")
        text_col.addWidget(self.status_lbl)
        text_col.addWidget(self.transcript_lbl)
        core_row.addLayout(text_col, stretch=1)

        self.listen_btn = QPushButton("Speak")
        self.listen_btn.setObjectName("GoldButton")
        self.listen_btn.setFixedSize(64, 34)
        self.listen_btn.clicked.connect(self.mic_clicked.emit)
        core_row.addWidget(self.listen_btn)
        shell_layout.addLayout(core_row)

        # Collapsible silent text-command bar
        self.text_bar = QWidget()
        tb_layout = QHBoxLayout(self.text_bar)
        tb_layout.setContentsMargins(0, 2, 0, 0)
        tb_layout.setSpacing(6)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("Type a silent directive (e.g., open downloads, set reminder in 10m)...")
        self.command_input.returnPressed.connect(self._submit_input)
        send_btn = QPushButton("Send")
        send_btn.setObjectName("GoldButton")
        send_btn.clicked.connect(self._submit_input)
        tb_layout.addWidget(self.command_input, stretch=1)
        tb_layout.addWidget(send_btn)
        self.text_bar.setVisible(False)
        shell_layout.addWidget(self.text_bar)

        # Dynamic command micro-card container
        self.card_container = QWidget()
        self.card_layout = QVBoxLayout(self.card_container)
        self.card_layout.setContentsMargins(0, 2, 0, 0)
        self.card_container.setVisible(False)
        shell_layout.addWidget(self.card_container)

        outer.addWidget(self._shell)
        self.apply_anchor_position()
        self._morph_height()

    def _toggle_text_input(self) -> None:
        visible = not self.text_bar.isVisible()
        self.text_bar.setVisible(visible)
        if visible:
            self.command_input.setFocus()
        self._morph_height()

    def _submit_input(self) -> None:
        text = self.command_input.text().strip()
        if not text:
            return
        self.command_input.clear()
        self.transcript_lbl.setText(f"> {text}")
        self.status_lbl.setText("DIRECTIVE RECEIVED // ROUTING...")
        self.text_submitted.emit(text)

    def _clear_card(self) -> None:
        if self._current_card_widget is not None:
            self.card_layout.removeWidget(self._current_card_widget)
            self._current_card_widget.deleteLater()
            self._current_card_widget = None
        self.card_container.setVisible(False)

    def _morph_height(self) -> None:
        self._shell.adjustSize()
        self.adjustSize()
        target_h = self.sizeHint().height()
        anim = QPropertyAnimation(self, b"maximumHeight", self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self.height())
        anim.setEndValue(target_h)
        anim.start()
        self._anim = anim
        self.setFixedHeight(target_h)

    def apply_anchor_position(self) -> None:
        settings = self._get_settings()
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        if (
            settings.overlay_anchor == OverlayAnchor.CUSTOM
            and settings.overlay_x is not None
            and settings.overlay_y is not None
        ):
            x = max(geo.left(), min(settings.overlay_x, geo.right() - self.width()))
            y = max(geo.top(), min(settings.overlay_y, geo.bottom() - 120))
        elif settings.overlay_anchor == OverlayAnchor.BOTTOM_CENTER:
            x = geo.center().x() - self.width() // 2
            y = geo.bottom() - 180
        elif settings.overlay_anchor == OverlayAnchor.TOP_RIGHT:
            x = geo.right() - self.width() - 24
            y = geo.top() + 24
        else:
            # TOP_CENTER default
            x = geo.center().x() - self.width() // 2
            y = geo.top() + 26
        self.move(x, y)

    def summon_and_focus(self, *, open_text: bool = False) -> None:
        if not self.isVisible():
            self.apply_anchor_position()
            self.show()
        self.raise_()
        if open_text:
            self.text_bar.setVisible(True)
            self.command_input.setFocus()
            self._morph_height()

    def on_pipeline_state(self, state: str) -> None:
        self.orb.set_pipeline_state(state)
        labels = {
            "idle_sentinel": "SENTINEL // LISTENING FOR WAKE WORD",
            "stealth_mic_closed": "STEALTH // MIC CLOSED (HOTKEY READY)",
            "listening": "LISTENING // SPEAK COMMAND",
            "thinking": "THINKING // ROUTING MODEL",
            "speaking": "SPEAKING // CLICK SPEAK TO INTERRUPT",
            "followup_window": "FOLLOW-UP WINDOW // REPLY NATURALLY",
            "lockdown": "EXCOMMUNICADO LOCKDOWN // SUSPENDED",
        }
        self.status_lbl.setText(labels.get(state, state.upper()))
        if state == "listening":
            self.summon_and_focus()
            self.transcript_lbl.setText("Listening...")

    def on_wake_detected(self, phrase: str) -> None:
        self.summon_and_focus()
        self.status_lbl.setText(f"WAKE WORD // '{phrase.upper()}'")
        self.orb.set_preset(OrbAnimationPreset.TACTICAL_SWEEP)

    def on_transcript_ready(self, text: str) -> None:
        self.transcript_lbl.setText(text)

    def on_turn_completed(self, result: TurnExecutionResult) -> None:
        self.summon_and_focus()
        self.orb.set_preset(result.orb_animation)
        tier_colors = {
            "reflex": ("#10B981", "#064E3B"),
            "balanced": ("#D4AF37", "#231D0B"),
            "high_table": ("#38BDF8", "#0C2D48"),
        }
        fg, bg = tier_colors.get(result.tier.value, ("#9CA3AF", "#181B21"))
        self.tier_badge.setText(f"{result.tier.value.upper()} • {result.latency_ms}ms")
        self.tier_badge.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {fg}; "
            "border-radius: 4px; padding: 2px 7px; font-family: 'Consolas', monospace; font-size: 10px;"
        )
        self.transcript_lbl.setText(result.spoken_reply)

        self._clear_card()
        card = build_card_for_turn(
            ui_card=result.ui_card,
            display_markdown=result.display_markdown,
            quick_actions=result.quick_actions,
            payload=result.card_payload,
            reminder_store=self._reminder_store,
            on_quick_action=self.text_submitted.emit,
            on_status_note=self.status_lbl.setText,
        )
        if card is not None:
            self._current_card_widget = card
            self.card_layout.addWidget(card)
            self.card_container.setVisible(True)
        self._morph_height()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            pos = self.pos()
            self.position_changed.emit(pos.x(), pos.y())

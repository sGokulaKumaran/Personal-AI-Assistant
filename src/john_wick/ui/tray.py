"""System Tray Icon (programmatically painted Continental Gold crest) & Context Menu."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from john_wick.config import AppSettings, BackgroundMode


def build_continental_crest_icon(lockdown: bool = False) -> QIcon:
    """Paint a crisp vector Continental crest icon in memory (zero broken .ico files)."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    accent = QColor("#EF4444") if lockdown else QColor("#D4AF37")
    p.setBrush(QColor("#0A0B0D"))
    p.setPen(QPen(accent, 4))
    p.drawEllipse(4, 4, 56, 56)

    p.setPen(QPen(accent, 2.5))
    p.drawEllipse(14, 14, 36, 36)

    p.setPen(QPen(QColor("#E5E7EB"), 3.2))
    # Stylized geometric "W" / crest mark
    p.drawLine(20, 24, 26, 42)
    p.drawLine(26, 42, 32, 29)
    p.drawLine(32, 29, 38, 42)
    p.drawLine(38, 42, 44, 24)
    p.end()
    return QIcon(pm)


class ContinentalTrayIcon(QSystemTrayIcon):
    """Persistent Windows System Tray controller for John Wick."""

    summon_requested = Signal()
    settings_requested = Signal()
    mode_changed = Signal(str)
    lockdown_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(build_continental_crest_icon(settings.kill_switches.master_lockdown), parent)
        self.setToolTip("John Wick — The Continental Assistant")

        self._menu = QMenu()
        self._menu.setStyleSheet(
            """
            QMenu {
                background-color: #121418;
                color: #E5E7EB;
                border: 1px solid #26282E;
                padding: 6px;
            }
            QMenu::item {
                padding: 6px 18px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #231D0B;
                color: #F5C451;
            }
            """
        )

        act_summon = QAction("Summon John Wick", self)
        act_summon.triggered.connect(self.summon_requested.emit)
        self._menu.addAction(act_summon)
        self._menu.addSeparator()

        self.act_always_on = QAction("Always-On Sentinel Mode", self, checkable=True)
        self.act_stealth = QAction("Hotkey-Only Stealth Mode", self, checkable=True)
        self.act_always_on.triggered.connect(
            lambda: self.mode_changed.emit(BackgroundMode.ALWAYS_ON_SENTINEL.value)
        )
        self.act_stealth.triggered.connect(
            lambda: self.mode_changed.emit(BackgroundMode.HOTKEY_STEALTH.value)
        )
        self._menu.addAction(self.act_always_on)
        self._menu.addAction(self.act_stealth)
        self._menu.addSeparator()

        self.act_lockdown = QAction("Excommunicado Lockdown (Kill-Switch)", self, checkable=True)
        self.act_lockdown.toggled.connect(self.lockdown_toggled.emit)
        self._menu.addAction(self.act_lockdown)

        act_settings = QAction("Continental Control Room (Settings)", self)
        act_settings.triggered.connect(self.settings_requested.emit)
        self._menu.addAction(act_settings)
        self._menu.addSeparator()

        act_quit = QAction("Quit John Wick", self)
        act_quit.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(act_quit)

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)
        self.sync_settings(settings)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.summon_requested.emit()

    def sync_settings(self, settings: AppSettings) -> None:
        self.setIcon(build_continental_crest_icon(settings.kill_switches.master_lockdown))
        self.act_always_on.setChecked(settings.background_mode == BackgroundMode.ALWAYS_ON_SENTINEL)
        self.act_stealth.setChecked(settings.background_mode == BackgroundMode.HOTKEY_STEALTH)
        self.act_lockdown.blockSignals(True)
        self.act_lockdown.setChecked(settings.kill_switches.master_lockdown)
        self.act_lockdown.blockSignals(False)

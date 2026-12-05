"""Reusable command-specific interactive HUD micro-cards rendered inside the overlay."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
import webbrowser

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from john_wick.core.schemas import UICardType
from john_wick.storage.reminder_store import ReminderRecord, ReminderStore


def _styled_card_frame(border_color: str = "#26282E", bg_color: str = "#121418") -> QFrame:
    frame = QFrame()
    frame.setStyleSheet(
        f"""
        QFrame {{
            background-color: {bg_color};
            border: 1px solid {border_color};
            border-radius: 10px;
        }}
        QLabel {{
            border: none;
            background: transparent;
        }}
        """
    )
    return frame


class LaunchCardWidget(QWidget):
    """Interactive card for opened folders/apps with containing-folder shortcut."""

    def __init__(self, payload: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = _styled_card_frame("#D4AF37")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        name = str(payload.get("name", "Target")).upper()
        path_str = str(payload.get("path", ""))
        status = str(payload.get("status", "Launched"))

        top = QHBoxLayout()
        badge = QLabel(f"LAUNCH // {name}")
        badge.setStyleSheet("color: #D4AF37; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        state_lbl = QLabel(status)
        state_lbl.setStyleSheet("color: #10B981; font-size: 11px; font-weight: 600;")
        top.addWidget(badge)
        top.addStretch()
        top.addWidget(state_lbl)
        layout.addLayout(top)

        path_lbl = QLabel(path_str)
        path_lbl.setWordWrap(True)
        path_lbl.setStyleSheet("color: #9CA3AF; font-family: 'Consolas', monospace; font-size: 11px;")
        layout.addWidget(path_lbl)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(100)
        bar.setTextVisible(False)
        bar.setFixedHeight(4)
        layout.addWidget(bar)

        if path_str:
            btn_row = QHBoxLayout()
            btn_row.addStretch()
            open_parent = QPushButton("Open Containing Folder")
            open_parent.setObjectName("GoldButton")
            open_parent.setFixedHeight(26)
            open_parent.clicked.connect(lambda: self._open_parent(path_str))
            btn_row.addWidget(open_parent)
            layout.addLayout(btn_row)

        root.addWidget(card)

    @staticmethod
    def _open_parent(path_str: str) -> None:
        import os

        p = Path(path_str)
        target = p.parent if p.is_file() else p
        if target.exists() and os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]


class CountdownCardWidget(QWidget):
    """Live ticking countdown card with +5m / Cancel inline interactive controls."""

    def __init__(
        self,
        reminder: ReminderRecord,
        store: ReminderStore,
        on_action: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._reminder = reminder
        self._store = store
        self._on_action = on_action

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = _styled_card_frame("#10B981")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        tag = QLabel(f"CHRONO // {reminder.mode.upper()} ({reminder.recurrence.upper()})")
        tag.setStyleSheet("color: #10B981; font-weight: 700; font-size: 11px;")
        header.addWidget(tag)
        header.addStretch()
        self._clock_lbl = QLabel("--:--:--")
        self._clock_lbl.setStyleSheet(
            "color: #F5C451; font-family: 'Consolas', monospace; font-size: 18px; font-weight: 700;"
        )
        header.addWidget(self._clock_lbl)
        layout.addLayout(header)

        msg_lbl = QLabel(reminder.message)
        msg_lbl.setWordWrap(True)
        msg_lbl.setStyleSheet("color: #E5E7EB; font-weight: 600;")
        layout.addWidget(msg_lbl)

        if reminder.mode == "departure" and reminder.metadata:
            meta = reminder.metadata
            sub = QLabel(
                f"Commute: {meta.get('commute_minutes', 0)}m + Prep: {meta.get('prep_minutes', 0)}m "
                f"| Due {reminder.due_at_utc.astimezone().strftime('%I:%M %p')}"
            )
            sub.setStyleSheet("color: #9CA3AF; font-size: 11px;")
            layout.addWidget(sub)

        btn_row = QHBoxLayout()
        add_5 = QPushButton("+5m")
        add_5.setObjectName("GoldButton")
        add_5.setFixedHeight(26)
        add_5.clicked.connect(self._extend_5m)

        cancel_btn = QPushButton("Cancel Timer")
        cancel_btn.setObjectName("CrimsonButton")
        cancel_btn.setFixedHeight(26)
        cancel_btn.clicked.connect(self._cancel)

        btn_row.addWidget(add_5)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

        root.addWidget(card)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._refresh_clock)
        self._timer.start()
        self.destroyed.connect(self._timer.stop)
        self._refresh_clock()

    def _refresh_clock(self) -> None:
        if self._store.db.is_closed:
            self._timer.stop()
            return
        fresh = self._store.get_by_id(self._reminder.id)
        if fresh is not None:
            self._reminder = fresh
        if self._reminder.status != "pending":
            self._clock_lbl.setText(self._reminder.status.upper())
            self._timer.stop()
            return
        delta = (self._reminder.due_at_utc - datetime.now(timezone.utc)).total_seconds()
        if delta <= 0:
            self._clock_lbl.setText("00:00:00")
            return
        secs = int(delta)
        hrs, rem = divmod(secs, 3600)
        mins, s = divmod(rem, 60)
        self._clock_lbl.setText(f"{hrs:02d}:{mins:02d}:{s:02d}")

    def _extend_5m(self) -> None:
        updated = self._store.extend_reminder(self._reminder.id, add_minutes=5)
        if updated:
            self._reminder = updated
            self._refresh_clock()
            if self._on_action:
                self._on_action("Extended timer by 5 minutes.")

    def _cancel(self) -> None:
        if self._store.cancel_reminder(self._reminder.id):
            self._clock_lbl.setText("CANCELLED")
            self._timer.stop()
            if self._on_action:
                self._on_action("Timer cancelled.")


class WebIntelCardWidget(QWidget):
    """Displays synthesized web summary and clickable https:// source citation chips."""

    def __init__(self, payload: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = _styled_card_frame("#38BDF8")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        title = QLabel(f"WEB INTEL // {str(payload.get('query', 'SEARCH'))[:48]}")
        title.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px;")
        layout.addWidget(title)

        summary = QTextBrowser()
        summary.setOpenExternalLinks(True)
        summary.setMarkdown(str(payload.get("summary", "")))
        summary.setMaximumHeight(110)
        summary.setStyleSheet("background: transparent; border: none; color: #E5E7EB; font-size: 12px;")
        layout.addWidget(summary)

        sources = payload.get("sources", []) or []
        if sources:
            chips_row = QHBoxLayout()
            chips_row.setSpacing(6)
            for src in sources[:3]:
                url = str(src.get("url", ""))
                domain = str(src.get("domain", "source"))
                if not url.startswith("https://"):
                    continue
                btn = QPushButton(f"{domain} ↗")
                btn.setFixedHeight(24)
                btn.setStyleSheet(
                    "font-size: 11px; padding: 2px 8px; border-color: #1E3A5F; color: #7DD3FC;"
                )
                btn.clicked.connect(lambda _chk=False, u=url: webbrowser.open(u, new=2))
                chips_row.addWidget(btn)
            chips_row.addStretch()
            layout.addLayout(chips_row)

        root.addWidget(card)


class TelemetryCardWidget(QWidget):
    """Animated segmented gauges for laptop CPU, RAM, Disk, and Battery."""

    def __init__(self, payload: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = _styled_card_frame("#D4AF37")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        hdr = QLabel("SYSTEM TELEMETRY // LAPTOP DIAGNOSTICS")
        hdr.setStyleSheet("color: #D4AF37; font-weight: 700; font-size: 11px;")
        layout.addWidget(hdr)

        metrics = [
            ("CPU", int(payload.get("cpu_percent", 0)), f"{payload.get('cpu_percent', 0)}%"),
            (
                "RAM",
                int(payload.get("ram_percent", 0)),
                f"{payload.get('ram_used_gb', 0)}/{payload.get('ram_total_gb', 0)} GB ({payload.get('ram_percent', 0)}%)",
            ),
            ("DISK", int(payload.get("disk_percent", 0)), f"{payload.get('disk_percent', 0)}%"),
        ]
        if payload.get("battery_percent") is not None:
            plugged = "AC" if payload.get("power_plugged") else "BAT"
            metrics.append(
                ("POWER", int(payload["battery_percent"]), f"{payload['battery_percent']}% ({plugged})")
            )

        for label, pct, val_text in metrics:
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(48)
            lbl.setStyleSheet("color: #9CA3AF; font-family: 'Consolas', monospace; font-size: 11px;")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(max(0, min(100, pct)))
            bar.setFormat(val_text)
            bar.setFixedHeight(16)
            row.addWidget(lbl)
            row.addWidget(bar)
            layout.addLayout(row)

        root.addWidget(card)


class LoadoutCardWidget(QWidget):
    """Displays step-by-step tactical workspace loadout execution status."""

    def __init__(self, payload: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = _styled_card_frame("#D4AF37")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(5)

        hdr = QLabel(f"TACTICAL LOADOUT // {str(payload.get('name', '')).upper()}")
        hdr.setStyleSheet("color: #D4AF37; font-weight: 700; font-size: 11px;")
        layout.addWidget(hdr)

        for step in payload.get("steps", []):
            ok = step.get("status") in ("ok", "armed")
            color = "#10B981" if ok else "#EF4444"
            line = QLabel(f"• {step.get('label', '')}  [{step.get('status', '')}]")
            line.setStyleSheet(f"color: {color}; font-family: 'Consolas', monospace; font-size: 11px;")
            layout.addWidget(line)

        root.addWidget(card)


class DeepAnswerCardWidget(QWidget):
    """Scrollable markdown answer card with Copy button and quick follow-up chips."""

    def __init__(
        self,
        *,
        markdown_text: str,
        quick_actions: list[str],
        is_crimson: bool = False,
        on_quick_action: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        border = "#DC2626" if is_crimson else "#26282E"
        bg = "#240A0D" if is_crimson else "#121418"
        card = _styled_card_frame(border, bg)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setMarkdown(markdown_text or "")
        browser.setMaximumHeight(130)
        browser.setStyleSheet("background: transparent; border: none; color: #E5E7EB; font-size: 12px;")
        layout.addWidget(browser)

        footer = QHBoxLayout()
        for q in quick_actions[:3]:
            pill = QPushButton(q)
            pill.setFixedHeight(24)
            pill.setStyleSheet("font-size: 11px; padding: 2px 8px;")
            if on_quick_action:
                pill.clicked.connect(lambda _c=False, cmd=q: on_quick_action(cmd))
            footer.addWidget(pill)
        footer.addStretch()

        copy_btn = QPushButton("Copy")
        copy_btn.setFixedHeight(24)
        copy_btn.setStyleSheet("font-size: 11px; padding: 2px 10px;")
        copy_btn.clicked.connect(lambda: self._copy_text(markdown_text))
        footer.addWidget(copy_btn)
        layout.addLayout(footer)

        root.addWidget(card)

    @staticmethod
    def _copy_text(text: str) -> None:
        from PySide6.QtGui import QGuiApplication

        cb = QGuiApplication.clipboard()
        if cb:
            cb.setText(text)


def build_card_for_turn(
    *,
    ui_card: UICardType,
    display_markdown: str,
    quick_actions: list[str],
    payload: dict[str, Any],
    reminder_store: ReminderStore,
    on_quick_action: Callable[[str], None] | None = None,
    on_status_note: Callable[[str], None] | None = None,
) -> QWidget | None:
    if ui_card == UICardType.LAUNCH_CARD and payload:
        return LaunchCardWidget(payload)
    if ui_card == UICardType.COUNTDOWN_CARD and "reminder" in payload:
        return CountdownCardWidget(payload["reminder"], reminder_store, on_action=on_status_note)
    if ui_card == UICardType.WEB_INTEL_CARD and payload:
        return WebIntelCardWidget(payload)
    if ui_card == UICardType.TELEMETRY_CARD and payload:
        return TelemetryCardWidget(payload)
    if ui_card == UICardType.LOADOUT_CARD and payload:
        return LoadoutCardWidget(payload)
    if display_markdown or quick_actions or ui_card == UICardType.CRIMSON_SECURITY_GATE:
        return DeepAnswerCardWidget(
            markdown_text=display_markdown,
            quick_actions=quick_actions,
            is_crimson=(ui_card == UICardType.CRIMSON_SECURITY_GATE),
            on_quick_action=on_quick_action,
        )
    return None

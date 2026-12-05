"""High-priority on-screen Reminder Alert Modal with Snooze and Complete controls."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from john_wick.storage.reminder_store import ReminderRecord, ReminderStore


class ReminderModal(QDialog):
    """Top-most Continental alert modal triggered when a scheduled reminder becomes due."""

    def __init__(
        self,
        record: ReminderRecord,
        store: ReminderStore,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._record = record
        self._store = store

        self.setWindowTitle("JOHN WICK // REMINDER ALERT")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.setMinimumWidth(420)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0D0E12;
                border: 2px solid #D4AF37;
                border-radius: 12px;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        tag_text = "OVERDUE CATCH-UP ALERT" if record.is_overdue else "CONTINENTAL SCHEDULE ALERT"
        tag = QLabel(f"CHRONO // {tag_text}")
        tag.setStyleSheet("color: #F5C451; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        layout.addWidget(tag)

        msg = QLabel(record.message)
        msg.setWordWrap(True)
        msg.setStyleSheet("color: #FFFFFF; font-size: 17px; font-weight: 700;")
        layout.addWidget(msg)

        due_local = record.due_at_utc.astimezone().strftime("%I:%M %p • %b %d")
        sub = QLabel(f"Scheduled for {due_local} ({record.recurrence.capitalize()})")
        sub.setStyleSheet("color: #9CA3AF; font-size: 12px;")
        layout.addWidget(sub)

        btn_row = QHBoxLayout()
        s5 = QPushButton("Snooze +5m")
        s5.clicked.connect(lambda: self._snooze(5))
        s15 = QPushButton("Snooze +15m")
        s15.clicked.connect(lambda: self._snooze(15))
        done_btn = QPushButton("Acknowledge")
        done_btn.setObjectName("GoldButton")
        done_btn.clicked.connect(self._acknowledge)

        btn_row.addWidget(s5)
        btn_row.addWidget(s15)
        btn_row.addStretch()
        btn_row.addWidget(done_btn)
        layout.addLayout(btn_row)

    def _snooze(self, mins: int) -> None:
        self._store.snooze_reminder(self._record.id, minutes=mins)
        self.accept()

    def _acknowledge(self) -> None:
        self._store.mark_completed(self._record.id)
        self.accept()

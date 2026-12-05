"""Background Reminder Scheduler Daemon surviving restarts via SQLite."""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from john_wick.storage.reminder_store import ReminderRecord, ReminderStore, utc_now

log = logging.getLogger("john_wick.scheduler")


class ReminderSchedulerDaemon:
    """Polls SQLite reminders every second and emits callback alerts when due."""

    def __init__(
        self,
        store: ReminderStore,
        on_due: Callable[[ReminderRecord], None],
        poll_interval_s: float = 1.0,
    ) -> None:
        self._store = store
        self._on_due = on_due
        self._poll_interval_s = poll_interval_s
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="JohnWickReminderDaemon", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def poll_once(self) -> list[ReminderRecord]:
        """Run one synchronous poll cycle (handy for tests and startup catch-up)."""
        now = utc_now()
        due_list = self._store.get_due_and_overdue(now_utc=now)
        fired: list[ReminderRecord] = []
        for rec in due_list:
            self._store.mark_fired(rec.id, now_utc=now)
            fired.append(rec)
            try:
                self._on_due(rec)
            except Exception as exc:
                log.exception("Failed delivering reminder #%s: %s", rec.id, exc)
        return fired

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception as exc:
                log.exception("Scheduler loop error: %s", exc)
            self._stop_event.wait(self._poll_interval_s)

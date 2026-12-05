"""Tests for reminder math, departure calculation, recurrence, and SQLite restart persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from john_wick.execution.scheduler import ReminderSchedulerDaemon
from john_wick.storage.database import DatabaseManager
from john_wick.storage.reminder_store import ReminderStore


def test_relative_duration_and_restart_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "persist.db"
    t0 = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)

    db1 = DatabaseManager(db_path)
    store1 = ReminderStore(db1)
    rec = store1.add_relative_reminder("Check deployment", duration_seconds=3600, now_utc=t0)
    assert rec.due_at_utc == datetime(2026, 12, 5, 11, 0, 0, tzinfo=timezone.utc)
    db1.close()

    # Simulate full app restart with a brand new DB connection
    db2 = DatabaseManager(db_path)
    store2 = ReminderStore(db2)
    pending = store2.list_pending(now_utc=t0 + timedelta(minutes=30))
    assert len(pending) == 1
    assert pending[0].message == "Check deployment"
    assert pending[0].is_overdue is False

    # Past due by 10 minutes (sleep/wake recovery) -> flagged as overdue and caught by daemon
    t_overdue = t0 + timedelta(minutes=70)
    due = store2.get_due_and_overdue(now_utc=t_overdue)
    assert len(due) == 1
    assert due[0].is_overdue is True
    db2.close()


def test_departure_reverse_time_math() -> None:
    # Local 18:00 -> arrive by 20:00 with 40m drive + 10m prep => leave at 19:10
    tz = timezone(timedelta(hours=5, minutes=30))
    now_local = datetime(2026, 12, 5, 18, 0, 0, tzinfo=tz)

    db = DatabaseManager(Path(":memory:")) if False else None
    from john_wick.storage.reminder_store import compute_departure_due

    leave_utc, meta = compute_departure_due(
        now_local,
        target_arrival_time="20:00",
        commute_minutes=40,
        prep_minutes=10,
    )
    leave_local = leave_utc.astimezone(tz)
    assert leave_local.hour == 19
    assert leave_local.minute == 10
    assert meta["total_lead_minutes"] == 50


def test_recurring_daily_reminder_auto_reschedules(isolated_env) -> None:
    store: ReminderStore = isolated_env["reminders"]
    t0 = datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)
    rec = store.add_relative_reminder("Daily standup", duration_seconds=60, recurrence="daily", now_utc=t0)

    next_rec = store.mark_fired(rec.id, now_utc=t0 + timedelta(seconds=65))
    assert next_rec is not None
    assert next_rec.status == "pending"
    assert next_rec.due_at_utc == rec.due_at_utc + timedelta(days=1)


def test_scheduler_daemon_fires_due_callbacks(isolated_env) -> None:
    store: ReminderStore = isolated_env["reminders"]
    past_due = datetime.now(timezone.utc) - timedelta(seconds=5)
    store.add_absolute_reminder("Verify backup", due_at_utc=past_due)

    fired_messages: list[str] = []
    daemon = ReminderSchedulerDaemon(store, on_due=lambda r: fired_messages.append(r.message))
    fired = daemon.poll_once()

    assert len(fired) == 1
    assert fired_messages == ["Verify backup"]
    assert store.list_pending() == []

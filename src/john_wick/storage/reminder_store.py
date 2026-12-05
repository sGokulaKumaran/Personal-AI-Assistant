"""Persistent reminder, relative duration, reverse departure math, and recurrence store."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any

from john_wick.storage.database import DatabaseManager


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_relative_due(now_utc: datetime, duration_seconds: int) -> datetime:
    if duration_seconds <= 0:
        raise ValueError("Reminder duration must be positive.")
    return now_utc + timedelta(seconds=duration_seconds)


def compute_departure_due(
    now_local: datetime,
    target_arrival_time: str,
    commute_minutes: int = 0,
    prep_minutes: int = 0,
) -> tuple[datetime, dict[str, Any]]:
    """Calculate departure reminder UTC timestamp from target arrival time minus commute & prep.

    `target_arrival_time` accepts ISO datetime or 24h 'HH:MM' local clock time.
    """
    if commute_minutes < 0 or prep_minutes < 0:
        raise ValueError("Commute and prep minutes must be non-negative.")

    if now_local.tzinfo is None:
        now_local = now_local.astimezone()

    cleaned = target_arrival_time.strip()
    if "T" in cleaned or "-" in cleaned:
        arrival_dt = datetime.fromisoformat(cleaned)
        if arrival_dt.tzinfo is None:
            arrival_dt = arrival_dt.replace(tzinfo=now_local.tzinfo)
    else:
        parts = cleaned.split(":")
        if len(parts) not in (2, 3):
            raise ValueError(f"Invalid target arrival time '{target_arrival_time}'.")
        hour = int(parts[0])
        minute = int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
        arrival_dt = datetime.combine(
            now_local.date(), time(hour=hour, minute=minute, second=second), tzinfo=now_local.tzinfo
        )
        if arrival_dt <= now_local:
            arrival_dt = arrival_dt + timedelta(days=1)

    total_lead = timedelta(minutes=commute_minutes + prep_minutes)
    leave_dt = arrival_dt - total_lead
    # If the arrival is later today (or tomorrow) and leave time ended up in the past only slightly
    # vs. clearly before now on an HH:MM schedule, keep it if ISO explicit; for HH:MM roll forward if needed.
    metadata = {
        "arrival_local": arrival_dt.isoformat(),
        "leave_local": leave_dt.isoformat(),
        "commute_minutes": commute_minutes,
        "prep_minutes": prep_minutes,
        "total_lead_minutes": commute_minutes + prep_minutes,
    }
    return leave_dt.astimezone(timezone.utc), metadata


def compute_next_recurrence(previous_due_utc: datetime, recurrence: str) -> datetime | None:
    rec = recurrence.strip().lower()
    if rec == "once":
        return None
    if rec == "daily":
        return previous_due_utc + timedelta(days=1)
    if rec == "weekdays":
        nxt = previous_due_utc + timedelta(days=1)
        while nxt.astimezone().weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    return None


@dataclass(frozen=True)
class ReminderRecord:
    id: int
    message: str
    due_at_utc: datetime
    created_at_utc: datetime
    recurrence: str
    status: str
    mode: str
    metadata: dict[str, Any]
    fired_at_utc: datetime | None = None
    is_overdue: bool = False

    @classmethod
    def from_row(cls, row: Any, now_utc: datetime | None = None) -> "ReminderRecord":
        due_dt = datetime.fromisoformat(row["due_at_utc"])
        created_dt = datetime.fromisoformat(row["created_at_utc"])
        fired_dt = datetime.fromisoformat(row["fired_at_utc"]) if row["fired_at_utc"] else None
        meta = json.loads(row["metadata_json"] or "{}")
        overdue = False
        if now_utc is not None and row["status"] == "pending":
            overdue = (now_utc - due_dt).total_seconds() > 120.0
        return cls(
            id=int(row["id"]),
            message=str(row["message"]),
            due_at_utc=due_dt,
            created_at_utc=created_dt,
            recurrence=str(row["recurrence"]),
            status=str(row["status"]),
            mode=str(row["mode"]),
            metadata=meta,
            fired_at_utc=fired_dt,
            is_overdue=overdue,
        )


class ReminderStore:
    """SQLite-backed CRUD & scheduling math for persistent desktop reminders."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_relative_reminder(
        self,
        message: str,
        duration_seconds: int,
        recurrence: str = "once",
        now_utc: datetime | None = None,
    ) -> ReminderRecord:
        now = now_utc or utc_now()
        due = compute_relative_due(now, duration_seconds)
        return self._insert(
            message=message,
            due_at_utc=due,
            created_at_utc=now,
            recurrence=recurrence,
            mode="relative",
            metadata={"duration_seconds": duration_seconds},
        )

    def add_departure_reminder(
        self,
        message: str,
        target_arrival_time: str,
        commute_minutes: int = 0,
        prep_minutes: int = 0,
        recurrence: str = "once",
        now_local: datetime | None = None,
    ) -> ReminderRecord:
        ref_local = now_local or datetime.now().astimezone()
        due_utc, metadata = compute_departure_due(
            ref_local,
            target_arrival_time=target_arrival_time,
            commute_minutes=commute_minutes,
            prep_minutes=prep_minutes,
        )
        return self._insert(
            message=message,
            due_at_utc=due_utc,
            created_at_utc=ref_local.astimezone(timezone.utc),
            recurrence=recurrence,
            mode="departure",
            metadata=metadata,
        )

    def add_absolute_reminder(
        self,
        message: str,
        due_at_utc: datetime,
        recurrence: str = "once",
        mode: str = "absolute",
        metadata: dict[str, Any] | None = None,
        now_utc: datetime | None = None,
    ) -> ReminderRecord:
        now = now_utc or utc_now()
        return self._insert(
            message=message,
            due_at_utc=due_at_utc.astimezone(timezone.utc),
            created_at_utc=now,
            recurrence=recurrence,
            mode=mode,
            metadata=metadata or {},
        )

    def _insert(
        self,
        *,
        message: str,
        due_at_utc: datetime,
        created_at_utc: datetime,
        recurrence: str,
        mode: str,
        metadata: dict[str, Any],
    ) -> ReminderRecord:
        rec = recurrence.strip().lower()
        if rec not in ("once", "daily", "weekdays"):
            rec = "once"
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO reminders(
                    message, due_at_utc, created_at_utc, recurrence, status, mode, metadata_json
                )
                VALUES (?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    message.strip(),
                    due_at_utc.astimezone(timezone.utc).isoformat(),
                    created_at_utc.astimezone(timezone.utc).isoformat(),
                    rec,
                    mode,
                    json.dumps(metadata),
                ),
            )
            reminder_id = cur.lastrowid
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return ReminderRecord.from_row(row)

    def get_by_id(self, reminder_id: int) -> ReminderRecord | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return ReminderRecord.from_row(row) if row else None

    def list_pending(self, now_utc: datetime | None = None) -> list[ReminderRecord]:
        now = now_utc or utc_now()
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' ORDER BY due_at_utc ASC"
            ).fetchall()
        return [ReminderRecord.from_row(r, now_utc=now) for r in rows]

    def list_all(self, limit: int = 50) -> list[ReminderRecord]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [ReminderRecord.from_row(r) for r in rows]

    def get_due_and_overdue(self, now_utc: datetime | None = None) -> list[ReminderRecord]:
        now = now_utc or utc_now()
        now_iso = now.astimezone(timezone.utc).isoformat()
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reminders
                WHERE status = 'pending' AND due_at_utc <= ?
                ORDER BY due_at_utc ASC
                """,
                (now_iso,),
            ).fetchall()
        return [ReminderRecord.from_row(r, now_utc=now) for r in rows]

    def mark_fired(self, reminder_id: int, now_utc: datetime | None = None) -> ReminderRecord | None:
        """Mark reminder as triggered; if recurring, automatically enqueue next occurrence."""
        now = now_utc or utc_now()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if not row:
                return None
            rec = ReminderRecord.from_row(row, now_utc=now)
            conn.execute(
                "UPDATE reminders SET status = 'fired', fired_at_utc = ? WHERE id = ?",
                (now.astimezone(timezone.utc).isoformat(), reminder_id),
            )

        next_due = compute_next_recurrence(rec.due_at_utc, rec.recurrence)
        if next_due is not None:
            while next_due <= now:
                nxt = compute_next_recurrence(next_due, rec.recurrence)
                if nxt is None:
                    break
                next_due = nxt
            return self.add_absolute_reminder(
                message=rec.message,
                due_at_utc=next_due,
                recurrence=rec.recurrence,
                mode=rec.mode,
                metadata=rec.metadata,
                now_utc=now,
            )
        return None

    def mark_completed(self, reminder_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE reminders SET status = 'completed' WHERE id = ?", (reminder_id,)
            )

    def snooze_reminder(
        self, reminder_id: int, minutes: int = 5, now_utc: datetime | None = None
    ) -> ReminderRecord | None:
        now = now_utc or utc_now()
        new_due = now + timedelta(minutes=max(1, minutes))
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE reminders
                SET status = 'pending', due_at_utc = ?, fired_at_utc = NULL
                WHERE id = ?
                """,
                (new_due.astimezone(timezone.utc).isoformat(), reminder_id),
            )
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return ReminderRecord.from_row(row, now_utc=now) if row else None

    def extend_reminder(self, reminder_id: int, add_minutes: int = 5) -> ReminderRecord | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if not row:
                return None
            current_due = datetime.fromisoformat(row["due_at_utc"])
            new_due = current_due + timedelta(minutes=add_minutes)
            conn.execute(
                "UPDATE reminders SET due_at_utc = ?, status = 'pending' WHERE id = ?",
                (new_due.astimezone(timezone.utc).isoformat(), reminder_id),
            )
            updated = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return ReminderRecord.from_row(updated) if updated else None

    def cancel_reminder(self, reminder_id: int) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE reminders SET status = 'cancelled' WHERE id = ? AND status IN ('pending', 'fired')",
                (reminder_id,),
            )
            return cur.rowcount > 0

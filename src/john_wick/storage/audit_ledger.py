"""Immutable security & model-routing audit ledger backed by SQLite."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from john_wick.logging_setup import redact_text
from john_wick.storage.database import DatabaseManager


@dataclass(frozen=True)
class AuditEntry:
    id: int
    timestamp_utc: str
    input_summary: str
    tier: str
    provider: str
    model: str
    latency_ms: int
    tool_name: str
    gate_decision: str
    outcome: str
    details: str

    @classmethod
    def from_row(cls, row: Any) -> "AuditEntry":
        return cls(
            id=int(row["id"]),
            timestamp_utc=str(row["timestamp_utc"]),
            input_summary=str(row["input_summary"]),
            tier=str(row["tier"]),
            provider=str(row["provider"]),
            model=str(row["model"]),
            latency_ms=int(row["latency_ms"]),
            tool_name=str(row["tool_name"]),
            gate_decision=str(row["gate_decision"]),
            outcome=str(row["outcome"]),
            details=str(row["details"]),
        )


class AuditLedger:
    """Appends and queries security & model-routing telemetry events."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def record(
        self,
        *,
        input_summary: str,
        tier: str,
        provider: str,
        model: str,
        latency_ms: int,
        tool_name: str,
        gate_decision: str,
        outcome: str,
        details: str = "",
    ) -> int:
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_summary = redact_text(input_summary)[:240]
        clean_details = redact_text(details)[:500]
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_ledger(
                    timestamp_utc, input_summary, tier, provider, model,
                    latency_ms, tool_name, gate_decision, outcome, details
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso,
                    clean_summary,
                    tier,
                    provider,
                    model,
                    int(latency_ms),
                    tool_name,
                    gate_decision,
                    outcome,
                    clean_details,
                ),
            )
            return int(cur.lastrowid)

    def list_recent(self, limit: int = 100, filter_gate: str | None = None) -> list[AuditEntry]:
        with self.db.transaction() as conn:
            if filter_gate and filter_gate != "ALL":
                rows = conn.execute(
                    """
                    SELECT * FROM audit_ledger
                    WHERE gate_decision = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (filter_gate, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_ledger ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [AuditEntry.from_row(r) for r in rows]

import React, { useEffect, useState } from "react";
import { HoloPanel } from "../HoloPanel";
import type { ReminderItem } from "../../lib/protocol";
import { sidecar } from "../../lib/ws";

interface ChronoPanelProps {
  reminder: ReminderItem;
}

function formatRemaining(dueIso: string): { text: string; pct: number } {
  const ms = new Date(dueIso).getTime() - Date.now();
  if (ms <= 0) return { text: "00:00:00", pct: 100 };
  const totalSec = Math.floor(ms / 1000);
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return { text: `${pad(h)}:${pad(m)}:${pad(s)}`, pct: Math.min(95, Math.max(8, 100 - (totalSec % 3600) / 36)) };
}

export const ChronoPanel: React.FC<ChronoPanelProps> = ({ reminder }) => {
  const [clock, setClock] = useState(() => formatRemaining(reminder.due_at_utc));
  const [statusNote, setStatusNote] = useState("");

  useEffect(() => {
    setClock(formatRemaining(reminder.due_at_utc));
    const timer = window.setInterval(() => {
      setClock(formatRemaining(reminder.due_at_utc));
    }, 500);
    return () => window.clearInterval(timer);
  }, [reminder.due_at_utc]);

  const extend5 = async () => {
    try {
      await sidecar.call("reminders.extend", { id: reminder.id, minutes: 5 });
      setStatusNote("+5m added");
    } catch {
      setStatusNote("Offline");
    }
  };

  const cancel = async () => {
    try {
      await sidecar.call("reminders.cancel", { id: reminder.id });
      setStatusNote("Cancelled");
    } catch {
      setStatusNote("Offline");
    }
  };

  const meta = reminder.metadata || {};

  return (
    <HoloPanel
      title={`CHRONO // ${reminder.mode.toUpperCase()}`}
      badge={statusNote || reminder.recurrence.toUpperCase()}
    >
      <div className="flex items-center justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="text-sm font-semibold text-[#E6FBFF] truncate">{reminder.message}</div>
          {reminder.mode === "departure" && (
            <div className="text-[11px] font-mono-tech text-[#00E5FF]/80 mt-1">
              Commute {String(meta.commute_minutes ?? 0)}m + Prep {String(meta.prep_minutes ?? 0)}m
            </div>
          )}
          <div className="flex items-center gap-2 mt-2.5">
            <button
              type="button"
              onClick={extend5}
              className="holo-btn px-2.5 py-1 rounded text-xs font-mono-tech"
            >
              +5m
            </button>
            <button
              type="button"
              onClick={cancel}
              className="holo-btn-threat px-2.5 py-1 rounded text-xs font-mono-tech"
            >
              Cancel
            </button>
          </div>
        </div>
        <div className="relative w-28 h-16 flex items-center justify-center">
          <span
            data-testid="chrono-countdown"
            className="font-orbitron text-lg text-[#00E5FF] drop-shadow-[0_0_8px_rgba(0,229,255,0.65)]"
          >
            {clock.text}
          </span>
        </div>
      </div>
    </HoloPanel>
  );
};

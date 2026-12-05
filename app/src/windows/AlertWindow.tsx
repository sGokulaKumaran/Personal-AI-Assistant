import React from "react";
import { BellRing } from "lucide-react";
import { useJarvisStore } from "../state/store";
import { closeWindow } from "../lib/tauri";
import { sidecar } from "../lib/ws";

export const AlertWindow: React.FC = () => {
  const activeReminder = useJarvisStore((s) => s.activeReminder);
  const setActiveReminder = useJarvisStore((s) => s.setActiveReminder);

  if (!activeReminder) {
    return (
      <div className="w-screen h-screen holo-glass-deep rounded-2xl p-5 flex items-center justify-center text-xs font-mono-tech text-[#00E5FF]">
        No active reminder alert.
      </div>
    );
  }

  const snooze = async (minutes: number) => {
    await sidecar.call("reminders.snooze", { id: activeReminder.id, minutes }).catch(() => {});
    setActiveReminder(null);
    void closeWindow("alert");
  };

  const complete = async () => {
    await sidecar.call("reminders.complete", { id: activeReminder.id }).catch(() => {});
    setActiveReminder(null);
    void closeWindow("alert");
  };

  return (
    <div className="w-screen h-screen holo-glass-deep holo-brackets rounded-2xl p-5 flex flex-col justify-between border border-[#FFB020]">
      <div className="flex items-center justify-between">
        <span className="text-xs font-orbitron text-[#FFB020] flex items-center gap-1.5">
          <BellRing className="w-4 h-4" />
          {activeReminder.is_overdue ? "OVERDUE // CATCH-UP ALERT" : "CHRONO // SCHEDULE ALERT"}
        </span>
        <span className="text-[11px] font-mono-tech text-[#E6FBFF]/65">
          {activeReminder.recurrence.toUpperCase()}
        </span>
      </div>

      <div className="text-lg font-bold text-[#E6FBFF] my-2">{activeReminder.message}</div>

      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <button type="button" onClick={() => void snooze(5)} className="holo-btn-amber px-3 py-1.5 rounded text-xs font-mono-tech">
            Snooze +5m
          </button>
          <button type="button" onClick={() => void snooze(15)} className="holo-btn-amber px-3 py-1.5 rounded text-xs font-mono-tech">
            Snooze +15m
          </button>
        </div>
        <button type="button" onClick={() => void complete()} className="holo-btn px-4 py-1.5 rounded text-xs font-orbitron">
          Acknowledge
        </button>
      </div>
    </div>
  );
};

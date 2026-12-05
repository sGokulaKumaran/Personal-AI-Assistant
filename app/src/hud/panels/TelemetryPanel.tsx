import React from "react";
import { HoloPanel } from "../HoloPanel";

interface TelemetryPanelProps {
  payload: Record<string, unknown>;
}

function ArcGauge({ label, pct, detail }: { label: string; pct: number; detail: string }) {
  const r = 24;
  const circ = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, pct));
  const offset = circ - (clamped / 100) * circ;
  const color = clamped > 85 ? "#FFB020" : "#00E5FF";

  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 64 64" className="w-16 h-16">
        <circle cx="32" cy="32" r={r} fill="none" stroke="rgba(0,229,255,0.16)" strokeWidth="4" />
        <circle
          cx="32"
          cy="32"
          r={r}
          fill="none"
          stroke={color}
          strokeWidth="4"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          strokeLinecap="round"
          transform="rotate(-90 32 32)"
        />
        <text
          x="32"
          y="36"
          textAnchor="middle"
          fill="#E6FBFF"
          fontSize="11"
          fontFamily="Orbitron, monospace"
        >
          {Math.round(clamped)}%
        </text>
      </svg>
      <span className="text-[10px] font-orbitron text-[#00E5FF] mt-0.5">{label}</span>
      <span className="text-[10px] font-mono-tech text-[#E6FBFF]/60">{detail}</span>
    </div>
  );
}

export const TelemetryPanel: React.FC<TelemetryPanelProps> = ({ payload }) => {
  const cpu = Number(payload.cpu_percent ?? 0);
  const ram = Number(payload.ram_percent ?? 0);
  const disk = Number(payload.disk_percent ?? 0);
  const batt = payload.battery_percent !== null && payload.battery_percent !== undefined ? Number(payload.battery_percent) : null;

  return (
    <HoloPanel title="TELEMETRY // DIAGNOSTICS" badge="LIVE">
      <div className="flex items-center justify-around py-1">
        <ArcGauge label="CPU" pct={cpu} detail={`${cpu}%`} />
        <ArcGauge
          label="RAM"
          pct={ram}
          detail={`${payload.ram_used_gb ?? 0}/${payload.ram_total_gb ?? 0}GB`}
        />
        <ArcGauge label="DISK" pct={disk} detail={`${disk}%`} />
        {batt !== null && (
          <ArcGauge
            label="POWER"
            pct={batt}
            detail={payload.power_plugged ? "AC" : "BAT"}
          />
        )}
      </div>
    </HoloPanel>
  );
};

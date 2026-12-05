import React from "react";
import type { PipelineStateName } from "../lib/protocol";
import { useJarvisStore } from "../state/store";

interface IdleOrbProps {
  pipelineState: PipelineStateName;
  healthStatus: "ok" | "warning" | "error";
  onClick: () => void;
}

export const IdleOrb: React.FC<IdleOrbProps> = ({
  pipelineState,
  healthStatus,
  onClick,
}) => {
  const assistantName = useJarvisStore((s) => s.settings?.preferences?.assistant_name) || "Hermes";
  const isLockdown = pipelineState === "lockdown";
  const ringColor = isLockdown ? "#FF2E4D" : "#00E5FF";
  const dotColor =
    isLockdown || healthStatus === "error"
      ? "#FF2E4D"
      : healthStatus === "warning"
        ? "#FFB020"
        : "#00E5FF";

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Summon JARVIS HUD"
      className="group relative w-20 h-20 rounded-full flex items-center justify-center cursor-pointer bg-transparent border-0 outline-none"
      title={`${assistantName} // Click to summon HUD`}
    >
      <svg viewBox="0 0 100 100" className="w-full h-full drop-shadow-[0_0_12px_rgba(0,229,255,0.65)]">
        <circle cx="50" cy="50" r="42" fill="rgba(2,10,16,0.85)" stroke={ringColor} strokeWidth="1.5" strokeOpacity="0.65" />
        <circle
          cx="50"
          cy="50"
          r="34"
          fill="none"
          stroke={ringColor}
          strokeWidth="2.5"
          strokeDasharray="24 10"
          className="origin-center animate-[spin_10s_linear_infinite]"
        />
        <circle
          cx="50"
          cy="50"
          r="24"
          fill="none"
          stroke="#E6FBFF"
          strokeWidth="1.5"
          strokeDasharray="12 8"
          className="origin-center animate-[spin_6s_linear_infinite_reverse]"
        />
        <circle cx="50" cy="50" r="11" fill={ringColor} fillOpacity="0.85" />
      </svg>
      <span
        className="absolute bottom-2 right-2 w-3 h-3 rounded-full border border-black"
        style={{ backgroundColor: dotColor, boxShadow: `0 0 8px ${dotColor}` }}
      />
    </button>
  );
};

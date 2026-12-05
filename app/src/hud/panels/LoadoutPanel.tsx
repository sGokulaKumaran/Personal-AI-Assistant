import React from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { HoloPanel } from "../HoloPanel";

interface LoadoutPanelProps {
  payload: Record<string, unknown>;
}

export const LoadoutPanel: React.FC<LoadoutPanelProps> = ({ payload }) => {
  const name = String(payload.name ?? "Loadout");
  const steps = (payload.steps as Array<{ label: string; status: string }>) ?? [];

  return (
    <HoloPanel title={`DEPLOY // ${name}`} badge="SEQUENCE">
      <div className="space-y-1.5">
        {steps.map((step, i) => {
          const ok = step.status === "ok" || step.status === "armed";
          return (
            <div key={i} className="flex items-center justify-between text-xs font-mono-tech">
              <div className="flex items-center gap-2">
                {ok ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#00E5FF]" />
                ) : (
                  <XCircle className="w-3.5 h-3.5 text-[#FF2E4D]" />
                )}
                <span className="text-[#E6FBFF]">{step.label}</span>
              </div>
              <span style={{ color: ok ? "#00E5FF" : "#FF2E4D" }}>{step.status.toUpperCase()}</span>
            </div>
          );
        })}
      </div>
    </HoloPanel>
  );
};

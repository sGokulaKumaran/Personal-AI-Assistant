import React from "react";
import type { RouterTrace } from "../lib/protocol";

interface NeuralPathwayProps {
  activeTier?: "reflex" | "balanced" | "high_table";
  provider?: string;
  model?: string;
  latencyMs?: number;
  traces: RouterTrace[];
}

const NODES: Array<{ key: "reflex" | "balanced" | "high_table"; label: string }> = [
  { key: "reflex", label: "REFLEX" },
  { key: "balanced", label: "BALANCED" },
  { key: "high_table", label: "HIGH-TABLE" },
];

export const NeuralPathway: React.FC<NeuralPathwayProps> = ({
  activeTier,
  provider,
  model,
  latencyMs,
  traces,
}) => {
  const latest = traces[traces.length - 1];
  const hasFailover = latest?.status === "failover";
  const hasInvalid = latest?.status === "invalid";

  return (
    <div
      data-testid="neural-pathway"
      className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg holo-glass text-[11px] font-mono-tech w-full"
    >
      <div className="flex items-center gap-2">
        {NODES.map((node, idx) => {
          const isActive = activeTier === node.key;
          const color = isActive
            ? hasInvalid
              ? "#FF2E4D"
              : hasFailover
                ? "#FFB020"
                : "#00E5FF"
            : "rgba(0,229,255,0.3)";
          return (
            <React.Fragment key={node.key}>
              <div className="flex items-center gap-1.5">
                <span
                  className="w-2 h-2 rounded-full transition-all"
                  style={{
                    backgroundColor: color,
                    boxShadow: isActive ? `0 0 10px ${color}` : "none",
                  }}
                />
                <span style={{ color: isActive ? "#E6FBFF" : "rgba(230,251,255,0.45)" }}>
                  {node.label}
                </span>
              </div>
              {idx < NODES.length - 1 && (
                <span className="h-[1px] w-5 bg-[#00E5FF]/30 inline-block" />
              )}
            </React.Fragment>
          );
        })}
      </div>
      <div className="flex items-center gap-2 text-[#00E5FF]/90 truncate">
        {provider && model && (
          <span className="truncate max-w-[230px]">
            {provider}/{model}
          </span>
        )}
        {typeof latencyMs === "number" && (
          <span className="text-[#E6FBFF]/75">{latencyMs}ms</span>
        )}
      </div>
    </div>
  );
};

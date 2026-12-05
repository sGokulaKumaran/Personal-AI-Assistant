import React from "react";
import { motion } from "framer-motion";
import { FolderOpen, Terminal } from "lucide-react";
import { HoloPanel } from "../HoloPanel";

interface LaunchPanelProps {
  payload: Record<string, unknown>;
}

export const LaunchPanel: React.FC<LaunchPanelProps> = ({ payload }) => {
  const name = String(payload.name ?? "Target");
  const path = String(payload.path ?? "");
  const status = String(payload.status ?? "Launched");
  const isApp = Boolean(payload.is_app);

  return (
    <HoloPanel title={`LAUNCH // ${name}`} badge={status.toUpperCase()}>
      <div className="flex items-center gap-3.5">
        <div className="w-11 h-11 rounded-lg border border-[#00E5FF]/50 bg-[#00E5FF]/10 flex items-center justify-center shrink-0">
          {isApp ? (
            <Terminal className="w-5 h-5 text-[#00E5FF]" />
          ) : (
            <FolderOpen className="w-5 h-5 text-[#00E5FF]" />
          )}
        </div>
        <div className="flex-1 min-w-0">
          <div className="text-xs text-[#E6FBFF]/65 uppercase tracking-wider">Resolved Path</div>
          <motion.div
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            className="text-xs font-mono-tech text-[#00E5FF] truncate"
            title={path}
          >
            {path}
          </motion.div>
          <div className="mt-2 h-1 w-full bg-[#00E5FF]/15 rounded overflow-hidden">
            <motion.div
              initial={{ width: 0 }}
              animate={{ width: "100%" }}
              transition={{ duration: 0.35 }}
              className="h-full bg-[#00E5FF]"
            />
          </div>
        </div>
      </div>
    </HoloPanel>
  );
};

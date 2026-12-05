import React from "react";
import { motion } from "framer-motion";

interface HoloPanelProps {
  title: string;
  badge?: string;
  threat?: boolean;
  children: React.ReactNode;
}

export const HoloPanel: React.FC<HoloPanelProps> = ({
  title,
  badge,
  threat = false,
  children,
}) => {
  return (
    <motion.div
      initial={{ opacity: 0, scaleY: 0.25, y: 12 }}
      animate={{ opacity: 1, scaleY: 1, y: 0 }}
      exit={{ opacity: 0, scaleY: 0.2, y: -8 }}
      transition={{ duration: 0.16, ease: "easeOut" }}
      className={`w-full rounded-xl p-3.5 holo-brackets ${
        threat ? "threat-glass" : "holo-glass"
      }`}
    >
      <div className="flex items-center justify-between mb-2 pb-1.5 border-b border-[#00E5FF]/20">
        <span
          className="text-xs font-orbitron tracking-widest uppercase"
          style={{ color: threat ? "#FF2E4D" : "#00E5FF" }}
        >
          {title}
        </span>
        {badge && (
          <span className="text-[11px] font-mono-tech px-2 py-0.5 rounded bg-[#00E5FF]/10 border border-[#00E5FF]/30 text-[#E6FBFF]">
            {badge}
          </span>
        )}
      </div>
      {children}
    </motion.div>
  );
};

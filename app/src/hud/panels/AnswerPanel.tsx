import React from "react";
import { Copy } from "lucide-react";
import { HoloPanel } from "../HoloPanel";

interface AnswerPanelProps {
  markdown: string;
  quickActions: string[];
  isThreat?: boolean;
  onQuickAction: (cmd: string) => void;
}

export const AnswerPanel: React.FC<AnswerPanelProps> = ({
  markdown,
  quickActions,
  isThreat = false,
  onQuickAction,
}) => {
  const copy = () => {
    void navigator.clipboard?.writeText(markdown);
  };

  return (
    <HoloPanel
      title={isThreat ? "SECURITY PROTOCOL // BLOCKED" : "JARVIS // BRIEFING"}
      threat={isThreat}
    >
      {markdown && (
        <div className="text-xs text-[#E6FBFF]/90 whitespace-pre-wrap leading-relaxed max-h-28 overflow-y-auto mb-2.5">
          {markdown}
        </div>
      )}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1.5 flex-wrap">
          {quickActions.slice(0, 3).map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => onQuickAction(q)}
              className="holo-btn px-2 py-0.5 rounded text-[11px] font-mono-tech"
            >
              {q}
            </button>
          ))}
        </div>
        {markdown && (
          <button
            type="button"
            onClick={copy}
            className="holo-btn px-2 py-0.5 rounded text-[11px] flex items-center gap-1"
          >
            <Copy className="w-3 h-3" /> Copy
          </button>
        )}
      </div>
    </HoloPanel>
  );
};

import React from "react";
import { ExternalLink } from "lucide-react";
import { HoloPanel } from "../HoloPanel";
import { sidecar } from "../../lib/ws";

interface WebIntelPanelProps {
  payload: Record<string, unknown>;
}

export const WebIntelPanel: React.FC<WebIntelPanelProps> = ({ payload }) => {
  const query = String(payload.query ?? "Web Search");
  const summary = String(payload.summary ?? "");
  const sources = (payload.sources as Array<{ title: string; domain: string; url: string }>) ?? [];

  const openUrl = (url: string) => {
    void sidecar.call("web.open", { url }).catch(() => {});
  };

  return (
    <HoloPanel title="WEB INTEL // SYNTHESIS" badge={query.slice(0, 26)}>
      {summary && (
        <p className="text-xs text-[#E6FBFF]/90 leading-relaxed whitespace-pre-line mb-2.5 max-h-24 overflow-y-auto">
          {summary}
        </p>
      )}
      {sources.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {sources.slice(0, 4).map((src, i) => (
            <button
              key={i}
              type="button"
              onClick={() => openUrl(src.url)}
              className="holo-btn px-2.5 py-1 rounded-md text-[11px] font-mono-tech flex items-center gap-1.5 hover:-translate-y-0.5 transition-transform"
              title={src.title}
            >
              <span>{src.domain}</span>
              <ExternalLink className="w-3 h-3 text-[#00E5FF]" />
            </button>
          ))}
        </div>
      )}
    </HoloPanel>
  );
};

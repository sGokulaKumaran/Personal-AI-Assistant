import React from "react";
import { useJarvisStore } from "../state/store";

interface TranscriptRingProps {
  partialText: string;
  finalText: string;
  replyWords: string[];
  fallbackReply: string;
}

export const TranscriptRing: React.FC<TranscriptRingProps> = ({
  partialText,
  finalText,
  replyWords,
  fallbackReply,
}) => {
  const assistantName = useJarvisStore((s) => s.settings?.preferences?.assistant_name) || "Hermes";
  const ringLabel = (partialText || finalText || `SAY "HEY ${assistantName.toUpperCase()}"`).toUpperCase();
  const displayReply = replyWords.length > 0 ? replyWords.join(" ") : fallbackReply;

  return (
    <div className="flex flex-col items-center w-full pointer-events-none">
      <svg viewBox="0 0 360 56" className="w-80 h-11 overflow-visible -mt-3">
        <defs>
          <path id="jarvis-arc" d="M 20,46 Q 180,4 340,46" fill="none" />
        </defs>
        <path d="M 20,46 Q 180,4 340,46" fill="none" stroke="rgba(0,229,255,0.28)" strokeWidth="1" />
        <text
          fill="#00E5FF"
          fontSize="11"
          fontFamily="JetBrains Mono, monospace"
          letterSpacing="1.6"
          textAnchor="middle"
        >
          <textPath href="#jarvis-arc" startOffset="50%">
            {ringLabel.slice(0, 56)}
          </textPath>
        </text>
      </svg>
      {displayReply && (
        <p
          data-testid="jarvis-reply-text"
          className="text-center text-[15px] font-semibold text-[#E6FBFF] px-6 mt-1 leading-snug max-w-[620px] drop-shadow-[0_0_8px_rgba(0,229,255,0.35)]"
        >
          {displayReply}
        </p>
      )}
    </div>
  );
};

import React, { useState } from "react";
import { Send } from "lucide-react";

interface CommandLineProps {
  onSubmit: (text: string) => void;
}

export const CommandLine: React.FC<CommandLineProps> = ({ onSubmit }) => {
  const [text, setText] = useState("");

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = text.trim();
    if (!clean) return;
    onSubmit(clean);
    setText("");
  };

  return (
    <form onSubmit={handleSend} className="flex items-center gap-2 w-full">
      <div className="flex-1 flex items-center gap-2 px-3 py-1.5 rounded-lg holo-glass border border-[#00E5FF]/35">
        <span className="text-[#00E5FF] font-mono-tech text-xs">&gt;_</span>
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Type a directive (e.g., open downloads, set a reminder in 1 minute)..."
          className="w-full bg-transparent border-0 outline-none text-sm font-mono-tech text-[#E6FBFF] placeholder:text-[#E6FBFF]/40"
        />
      </div>
      <button
        type="submit"
        aria-label="Send directive"
        className="holo-btn px-3 py-1.5 rounded-lg flex items-center gap-1.5 text-xs font-orbitron"
      >
        <Send className="w-3.5 h-3.5" />
        SEND
      </button>
    </form>
  );
};

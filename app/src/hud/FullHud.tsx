import React, { useEffect, useState } from "react";
import { Minimize2, Settings } from "lucide-react";
import type {
  PipelineStateName,
  ReminderItem,
  RouterTrace,
  TelemetryData,
  TurnResult,
  WeatherData,
} from "../lib/protocol";
import { setHudClickthrough } from "../lib/tauri";
import { sidecar } from "../lib/ws";
import { ArcReactorCore } from "./ArcReactorCore";
import { TranscriptRing } from "./TranscriptRing";
import { NeuralPathway } from "./NeuralPathway";
import { PanelRouter } from "./panels/PanelRouter";
import { CommandLine } from "./CommandLine";

interface FullHudProps {
  pipelineState: PipelineStateName;
  micLevel: number;
  ttsLevel: number;
  partialTranscript: string;
  finalTranscript: string;
  streamedReplyWords: string[];
  lastTurn: TurnResult | null;
  routerTraces: RouterTrace[];
  telemetry: TelemetryData | null;
  telemetryHistory: number[];
  weather: WeatherData | null;
  onCollapse: () => void;
  onOpenWorkshop: () => void;
  onSubmitText: (text: string) => void;
}

export const FullHud: React.FC<FullHudProps> = ({
  pipelineState,
  micLevel,
  ttsLevel,
  partialTranscript,
  finalTranscript,
  streamedReplyWords,
  lastTurn,
  routerTraces,
  telemetry,
  telemetryHistory,
  weather,
  onCollapse,
  onOpenWorkshop,
  onSubmitText,
}) => {
  const [clock, setClock] = useState(() => new Date());
  const [reminders, setReminders] = useState<ReminderItem[]>([]);

  useEffect(() => {
    const t = window.setInterval(() => setClock(new Date()), 1000);
    void sidecar
      .call<{ reminders: ReminderItem[] }>("reminders.list")
      .then((r) => setReminders(r.reminders))
      .catch(() => {});
    return () => window.clearInterval(t);
  }, []);

  const enterInteractive = () => void setHudClickthrough(false);
  const leaveInteractive = () => void setHudClickthrough(true);

  return (
    <div className="w-screen h-screen bg-[#02070B]/45 flex items-center justify-between p-8 gap-6">
      {/* Left Wall: Clock, Weather, Upcoming Reminders */}
      <div
        onMouseEnter={enterInteractive}
        onMouseLeave={leaveInteractive}
        className="w-80 flex flex-col gap-4 pointer-events-auto"
      >
        <div className="holo-glass holo-brackets rounded-xl p-4">
          <div className="text-[11px] font-mono-tech text-[#00E5FF] tracking-widest">
            CHRONOMETER // LOCAL
          </div>
          <div className="font-orbitron text-3xl text-[#E6FBFF] mt-1">
            {clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
          </div>
          <div className="text-xs text-[#E6FBFF]/65 mt-0.5">
            {clock.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" })}
          </div>
        </div>

        <div className="holo-glass holo-brackets rounded-xl p-4">
          <div className="text-[11px] font-mono-tech text-[#00E5FF] tracking-widest">
            ATMOSPHERE // OPEN-METEO
          </div>
          {weather?.configured && !weather.error ? (
            <div className="mt-1.5">
              <div className="flex items-baseline justify-between">
                <span className="font-orbitron text-2xl text-[#E6FBFF]">{weather.temp_c}°C</span>
                <span className="text-xs text-[#00E5FF]">{weather.condition}</span>
              </div>
              <div className="text-xs font-mono-tech text-[#E6FBFF]/65 mt-1">
                {weather.city} • Wind {weather.wind_kmh} km/h • RH {weather.humidity}%
              </div>
            </div>
          ) : (
            <div className="text-xs text-[#E6FBFF]/60 mt-1.5">
              {weather?.error || "Configure city in Stark Workshop."}
            </div>
          )}
        </div>

        <div className="holo-glass holo-brackets rounded-xl p-4 max-h-60 overflow-y-auto">
          <div className="text-[11px] font-mono-tech text-[#00E5FF] tracking-widest mb-2">
            SCHEDULED DIRECTIVES ({reminders.length})
          </div>
          {reminders.length === 0 ? (
            <div className="text-xs text-[#E6FBFF]/50">No pending reminders.</div>
          ) : (
            <div className="space-y-2">
              {reminders.slice(0, 5).map((r) => (
                <div key={r.id} className="text-xs border-l-2 border-[#00E5FF]/50 pl-2">
                  <div className="text-[#E6FBFF] font-semibold truncate">{r.message}</div>
                  <div className="text-[10px] font-mono-tech text-[#00E5FF]/75">
                    {new Date(r.due_at_utc).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Center Core + Transcript Ring + Panels */}
      <div
        onMouseEnter={enterInteractive}
        onMouseLeave={leaveInteractive}
        className="flex-1 max-w-2xl flex flex-col items-center gap-3 pointer-events-auto"
      >
        <div className="flex items-center gap-2 self-end">
          <button
            type="button"
            onClick={onOpenWorkshop}
            className="holo-btn px-3 py-1 rounded text-xs font-orbitron flex items-center gap-1.5"
          >
            <Settings className="w-3.5 h-3.5" /> WORKSHOP
          </button>
          <button
            type="button"
            onClick={onCollapse}
            className="holo-btn px-3 py-1 rounded text-xs font-orbitron flex items-center gap-1.5"
          >
            <Minimize2 className="w-3.5 h-3.5" /> COLLAPSE (ESC)
          </button>
        </div>

        <ArcReactorCore
          pipelineState={pipelineState}
          micLevel={micLevel}
          ttsLevel={ttsLevel}
          size={260}
        />
        <TranscriptRing
          partialText={partialTranscript}
          finalText={finalTranscript}
          replyWords={streamedReplyWords}
          fallbackReply={lastTurn?.spoken_reply ?? ""}
        />
        <NeuralPathway
          activeTier={lastTurn?.tier}
          provider={lastTurn?.provider}
          model={lastTurn?.model}
          latencyMs={lastTurn?.latency_ms}
          traces={routerTraces}
        />
        <PanelRouter turn={lastTurn} onQuickAction={onSubmitText} />
        <CommandLine onSubmit={onSubmitText} />
      </div>

      {/* Right Wall: Live CPU Sparkline, Memory/Battery, Network */}
      <div
        onMouseEnter={enterInteractive}
        onMouseLeave={leaveInteractive}
        className="w-80 flex flex-col gap-4 pointer-events-auto"
      >
        <div className="holo-glass holo-brackets rounded-xl p-4">
          <div className="text-[11px] font-mono-tech text-[#00E5FF] tracking-widest mb-2">
            CORE TELEMETRY // 1HZ
          </div>
          {telemetry ? (
            <div className="space-y-2.5 text-xs font-mono-tech">
              <div className="flex justify-between">
                <span>CPU LOAD</span>
                <span className="text-[#00E5FF]">{telemetry.cpu_percent}%</span>
              </div>
              <div className="flex items-end gap-0.5 h-10 bg-[#00E5FF]/5 p-1 rounded">
                {telemetryHistory.map((v, i) => (
                  <div
                    key={i}
                    className="flex-1 bg-[#00E5FF]/70 rounded-t"
                    style={{ height: `${Math.max(8, Math.min(100, v))}%` }}
                  />
                ))}
              </div>
              <div className="flex justify-between">
                <span>MEMORY</span>
                <span className="text-[#00E5FF]">
                  {telemetry.ram_used_gb}/{telemetry.ram_total_gb} GB ({telemetry.ram_percent}%)
                </span>
              </div>
              <div className="flex justify-between">
                <span>NETWORK</span>
                <span className="text-[#E6FBFF]/80">
                  ↓{telemetry.net_down_kbps} / ↑{telemetry.net_up_kbps} KB/s
                </span>
              </div>
              {telemetry.battery_percent !== null && (
                <div className="flex justify-between">
                  <span>POWER CELL</span>
                  <span className="text-[#00E5FF]">
                    {telemetry.battery_percent}% ({telemetry.power_plugged ? "AC" : "BAT"})
                  </span>
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-[#E6FBFF]/50">Sampling telemetry...</div>
          )}
        </div>
      </div>
    </div>
  );
};

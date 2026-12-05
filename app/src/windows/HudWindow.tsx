import React, { useEffect } from "react";
import { Maximize2, Mic, Minimize2, Settings, X } from "lucide-react";
import { useJarvisStore } from "../state/store";
import {
  listenTauriEvent,
  openWindow,
  setHudTier as tauriSetHudTier,
} from "../lib/tauri";
import { sidecar } from "../lib/ws";
import { hudSfx } from "../sound/sfx";
import { ArcReactorCore } from "../hud/ArcReactorCore";
import { IdleOrb } from "../hud/IdleOrb";
import { TranscriptRing } from "../hud/TranscriptRing";
import { NeuralPathway } from "../hud/NeuralPathway";
import { PanelRouter } from "../hud/panels/PanelRouter";
import { CommandLine } from "../hud/CommandLine";
import { FullHud } from "../hud/FullHud";
import type { AppSettingsPayload, PipelineStateName, TelemetryData, WeatherData } from "../lib/protocol";

export const HudWindow: React.FC = () => {
  const {
    hudTier,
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
    healthAlert,
    settings,
    setHudTier,
    setTelemetry,
    setWeather,
  } = useJarvisStore();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && hudTier !== "idle") {
        setHudTier("idle");
        void tauriSetHudTier("idle");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hudTier, setHudTier]);

  useEffect(() => {
    let unlistenTier: (() => void) | undefined;
    let unlistenSummon: (() => void) | undefined;
    let unlistenLock: (() => void) | undefined;
    let unlistenBgMode: (() => void) | undefined;

    void listenTauriEvent<string>("hud-tier", (tier) => {
      if (tier === "idle" || tier === "hud" || tier === "fullhud") {
        setHudTier(tier);
      }
    }).then((fn) => {
      unlistenTier = fn;
    });

    void listenTauriEvent("hud-summon-listen", () => {
      setHudTier("hud");
      hudSfx.wake();
      void sidecar.call("trigger_listen").catch(() => {});
    }).then((fn) => {
      unlistenSummon = fn;
    });

    void listenTauriEvent("toggle-lockdown", () => {
      void sidecar
        .call<{ settings: AppSettingsPayload }>("security.set_lockdown", {})
        .then((res) => {
          if (res?.settings) useJarvisStore.getState().setSettings(res.settings);
        })
        .catch(() => {});
    }).then((fn) => {
      unlistenLock = fn;
    });

    void listenTauriEvent("toggle-bg-mode", () => {
      void sidecar
        .call<{ settings: AppSettingsPayload }>("security.set_mode", {})
        .then((res) => {
          if (res?.settings) useJarvisStore.getState().setSettings(res.settings);
        })
        .catch(() => {});
    }).then((fn) => {
      unlistenBgMode = fn;
    });

    return () => {
      unlistenTier?.();
      unlistenSummon?.();
      unlistenLock?.();
      unlistenBgMode?.();
    };
  }, [setHudTier]);

  // Poll telemetry & weather in FullHUD mode
  useEffect(() => {
    if (hudTier !== "fullhud") return;
    const sample = () => {
      void sidecar.call<TelemetryData>("telemetry.get").then(setTelemetry).catch(() => {});
    };
    sample();
    void sidecar.call<WeatherData>("weather.get").then(setWeather).catch(() => {});
    const iv = window.setInterval(sample, 1000);
    return () => window.clearInterval(iv);
  }, [hudTier, setTelemetry, setWeather]);

  // Open boot window automatically on first launch if onboarding isn't complete
  useEffect(() => {
    if (settings && !settings.onboarding_complete) {
      void openWindow("boot");
    }
  }, [settings]);

  const switchTier = (tier: "idle" | "hud" | "fullhud") => {
    setHudTier(tier);
    void tauriSetHudTier(tier);
    if (tier !== "idle") hudSfx.panelOpen();
  };

  const submitDirective = (text: string) => {
    void sidecar.call("submit_text", { text }).catch(() => {});
  };

  const healthStatus: "ok" | "warning" | "error" =
    pipelineState === "lockdown"
      ? "error"
      : healthAlert?.status === "error"
        ? "error"
        : healthAlert
          ? "warning"
          : "ok";

  if (hudTier === "idle") {
    return (
      <div className="w-screen h-screen flex items-center justify-center">
        <IdleOrb
          pipelineState={pipelineState}
          healthStatus={healthStatus}
          onClick={() => switchTier("hud")}
        />
      </div>
    );
  }

  if (hudTier === "fullhud") {
    return (
      <FullHud
        pipelineState={pipelineState}
        micLevel={micLevel}
        ttsLevel={ttsLevel}
        partialTranscript={partialTranscript}
        finalTranscript={finalTranscript}
        streamedReplyWords={streamedReplyWords}
        lastTurn={lastTurn}
        routerTraces={routerTraces}
        telemetry={telemetry}
        telemetryHistory={telemetryHistory}
        weather={weather}
        onCollapse={() => switchTier("idle")}
        onOpenWorkshop={() => void openWindow("workshop")}
        onSubmitText={submitDirective}
      />
    );
  }

  const stateBadge: Record<PipelineStateName, string> = {
    idle_sentinel: "SENTINEL // READY",
    stealth_mic_closed: "STEALTH // HOTKEY ONLY",
    listening: "LISTENING // AUDIO ACTIVE",
    thinking: "THINKING // ROUTING",
    speaking: "SPEAKING // REPLYING",
    followup_window: "FOLLOW-UP WINDOW",
    lockdown: "EXCOMMUNICADO LOCKDOWN",
    wake_detected: "WAKE CONFIRMED",
  };

  return (
    <div className="w-screen h-screen p-2 flex items-center justify-center">
      <div className="w-full h-full rounded-2xl holo-glass-deep holo-brackets p-4 flex flex-col justify-between gap-2.5">
        {/* Top bar (draggable) */}
        <div
          data-tauri-drag-region
          className="flex items-center justify-between gap-2 pb-1.5 border-b border-[#00E5FF]/20 cursor-move"
        >
          <div className="flex items-center gap-2">
            <span className="font-orbitron text-xs tracking-widest text-[#00E5FF]">
              {(settings?.preferences?.assistant_name || "Hermes").toUpperCase()} // JARVIS HUD
            </span>
            <span
              data-testid="hud-state-badge"
              className={`text-[10px] font-mono-tech px-2 py-0.5 rounded border ${
                pipelineState === "lockdown"
                  ? "border-[#FF2E4D] text-[#FF2E4D] bg-[#FF2E4D]/10"
                  : "border-[#00E5FF]/35 text-[#E6FBFF]/80 bg-[#00E5FF]/10"
              }`}
            >
              {stateBadge[pipelineState]}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void sidecar.call("trigger_listen").catch(() => {})}
              className="holo-btn px-2 py-1 rounded text-xs flex items-center gap-1"
              title="Listen / Interrupt"
            >
              <Mic className="w-3.5 h-3.5 text-[#00E5FF]" />
              Speak
            </button>
            <button
              type="button"
              onClick={() => switchTier("fullhud")}
              className="holo-btn p-1.5 rounded"
              title="Full-Screen Holographic HUD"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => void openWindow("workshop")}
              className="holo-btn p-1.5 rounded"
              title="Stark Workshop"
            >
              <Settings className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => switchTier("idle")}
              className="holo-btn p-1.5 rounded"
              title="Collapse to Orb (Esc)"
            >
              {hudTier === "hud" ? <Minimize2 className="w-3.5 h-3.5" /> : <X className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>

        {/* Health Warning Banner if models missing */}
        {healthAlert && (
          <div className="flex items-center justify-between px-3 py-1.5 rounded bg-[#FFB020]/15 border border-[#FFB020]/50 text-xs text-[#FFE4B5]">
            <span>{healthAlert.message}</span>
            <button
              type="button"
              onClick={() => void openWindow("boot")}
              className="holo-btn-amber px-2 py-0.5 rounded text-[11px]"
            >
              Fix in Boot Setup
            </button>
          </div>
        )}

        {/* Center Arc-Reactor + Transcript Ring */}
        <div className="flex flex-col items-center justify-center flex-1 min-h-0">
          <ArcReactorCore
            pipelineState={pipelineState}
            micLevel={micLevel}
            ttsLevel={ttsLevel}
            size={195}
          />
          <TranscriptRing
            partialText={partialTranscript}
            finalText={finalTranscript}
            replyWords={streamedReplyWords}
            fallbackReply={lastTurn?.spoken_reply ?? "Standing by, sir."}
          />
        </div>

        {/* Neural Pathway + Dynamic Holo Panel + Command Line */}
        <div className="flex flex-col gap-2">
          <NeuralPathway
            activeTier={lastTurn?.tier}
            provider={lastTurn?.provider}
            model={lastTurn?.model}
            latencyMs={lastTurn?.latency_ms}
            traces={routerTraces}
          />
          <PanelRouter turn={lastTurn} onQuickAction={submitDirective} />
          <CommandLine onSubmit={submitDirective} />
        </div>
      </div>
    </div>
  );
};

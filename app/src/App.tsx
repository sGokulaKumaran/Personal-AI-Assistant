import React, { useEffect } from "react";
import type {
  AppSettingsPayload,
  GateRequest,
  PipelineStateName,
  ReminderItem,
  RouterTrace,
  TurnResult,
  WindowRole,
} from "./lib/protocol";
import { getWsConfig, listenTauriEvent, openWindow, setHudTier } from "./lib/tauri";
import { sidecar } from "./lib/ws";
import { hudSfx } from "./sound/sfx";
import { useJarvisStore } from "./state/store";
import { HudWindow } from "./windows/HudWindow";
import { GateWindow } from "./windows/GateWindow";
import { AlertWindow } from "./windows/AlertWindow";
import { BootWindow } from "./windows/BootWindow";
import { WorkshopWindow } from "./windows/workshop/WorkshopWindow";

function getWindowRoleFromUrl(): WindowRole {
  const params = new URLSearchParams(window.location.search);
  const w = params.get("window");
  if (w === "workshop" || w === "gate" || w === "alert" || w === "boot" || w === "hud") {
    return w;
  }
  return "hud";
}

export const App: React.FC = () => {
  const role = getWindowRoleFromUrl();

  useEffect(() => {
    const store = useJarvisStore.getState();

    const unsub = sidecar.onEvent((evt, data) => {
      switch (evt) {
        case "state": {
          const st = String(data.state ?? "idle_sentinel") as PipelineStateName;
          store.setPipelineState(st);
          if (st === "wake_detected" || st === "listening") {
            hudSfx.wake();
            if (role === "hud" && store.hudTier === "idle") {
              store.setHudTier("hud");
              void setHudTier("hud");
            }
          }
          break;
        }
        case "mic_level":
          store.setMicLevel(Number(data.level ?? 0));
          break;
        case "tts_level":
          store.setTtsLevel(Number(data.level ?? 0));
          break;
        case "partial_transcript":
          store.setPartialTranscript(String(data.text ?? ""));
          break;
        case "final_transcript":
          store.setFinalTranscript(String(data.text ?? ""));
          store.setPartialTranscript("");
          break;
        case "reply_start":
          store.resetReplyWords();
          break;
        case "reply_word":
          store.pushReplyWord(String(data.word ?? ""));
          break;
        case "turn_result": {
          const turn = data as unknown as TurnResult;
          store.setLastTurn(turn);
          if (role === "hud" && store.hudTier === "idle") {
            store.setHudTier("hud");
            void setHudTier("hud");
          }
          hudSfx.panelOpen();
          break;
        }
        case "router_trace":
          store.pushRouterTrace(data as unknown as RouterTrace);
          break;
        case "gate_request":
          store.setGateRequest(data as unknown as GateRequest);
          if (role === "hud") {
            void openWindow("gate");
          }
          break;
        case "gate_closed":
          store.setGateRequest(null);
          break;
        case "reminder_due":
          store.setActiveReminder(data as unknown as ReminderItem);
          if (role === "hud") {
            void openWindow("alert");
          }
          break;
        case "health":
          store.setHealthAlert(
            data as { status: string; code: string; message: string; action?: string }
          );
          break;
        case "download_progress":
          store.setDownloadProgress(
            data as { kind: string; target: string; percent: number; message: string }
          );
          break;
        case "ui_action":
          if (role === "hud") {
            if (data.action === "collapse") {
              store.setHudTier("idle");
              void setHudTier("idle");
            } else if (data.action === "fullhud") {
              store.setHudTier("fullhud");
              void setHudTier("fullhud");
            }
          }
          break;
      }
    });

    const connectSidecar = async () => {
      try {
        const cfg = await getWsConfig();
        if (cfg.error) {
          store.setHealthAlert({ status: "error", code: "sidecar_error", message: cfg.error });
        }
        if (cfg.port <= 0) return;
        await sidecar.connect(cfg);
        store.setConnected(true);
        store.setHealthAlert(null);
        if (role !== "gate" && role !== "alert") {
          const sRes = await sidecar.call<{ settings: AppSettingsPayload }>("settings.get").catch(() => null);
          if (sRes?.settings) {
            store.setSettings(sRes.settings);
            hudSfx.enabled = sRes.settings.ui_sounds;
          }
        }
      } catch {
        // Sidecar may still be booting; sidecar-ready listener will trigger reconnect
      }
    };

    void connectSidecar();

    let unlistenReady: (() => void) | undefined;
    let unlistenRestart: (() => void) | undefined;
    let unlistenCrash: (() => void) | undefined;

    void listenTauriEvent("sidecar-ready", () => {
      void connectSidecar();
    }).then((fn) => {
      unlistenReady = fn;
    });
    void listenTauriEvent("sidecar-restarted", () => {
      void connectSidecar();
    }).then((fn) => {
      unlistenRestart = fn;
    });
    void listenTauriEvent<string>("sidecar-crashed", (msg) => {
      store.setConnected(false);
      store.setHealthAlert({ status: "error", code: "sidecar_crashed", message: msg });
    }).then((fn) => {
      unlistenCrash = fn;
    });

    return () => {
      unsub();
      unlistenReady?.();
      unlistenRestart?.();
      unlistenCrash?.();
    };
  }, [role]);

  if (role === "workshop") return <WorkshopWindow />;
  if (role === "gate") return <GateWindow />;
  if (role === "alert") return <AlertWindow />;
  if (role === "boot") return <BootWindow />;
  return <HudWindow />;
};

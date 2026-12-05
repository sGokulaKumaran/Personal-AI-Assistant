import { create } from "zustand";
import type {
  AppSettingsPayload,
  GateRequest,
  PipelineStateName,
  ReminderItem,
  RouterTrace,
  TelemetryData,
  TurnResult,
  WeatherData,
} from "../lib/protocol";

export type HudTier = "idle" | "hud" | "fullhud";

interface JarvisState {
  connected: boolean;
  hudTier: HudTier;
  pipelineState: PipelineStateName;
  micLevel: number;
  ttsLevel: number;
  partialTranscript: string;
  finalTranscript: string;
  streamedReplyWords: string[];
  lastTurn: TurnResult | null;
  routerTraces: RouterTrace[];
  gateRequest: GateRequest | null;
  activeReminder: ReminderItem | null;
  telemetry: TelemetryData | null;
  telemetryHistory: number[];
  weather: WeatherData | null;
  healthAlert: { status: string; code: string; message: string; action?: string } | null;
  settings: AppSettingsPayload | null;
  downloadProgress: { kind: string; target: string; percent: number; message: string } | null;

  setConnected: (v: boolean) => void;
  setHudTier: (tier: HudTier) => void;
  setPipelineState: (s: PipelineStateName) => void;
  setMicLevel: (v: number) => void;
  setTtsLevel: (v: number) => void;
  setPartialTranscript: (t: string) => void;
  setFinalTranscript: (t: string) => void;
  resetReplyWords: () => void;
  pushReplyWord: (w: string) => void;
  setLastTurn: (t: TurnResult) => void;
  pushRouterTrace: (tr: RouterTrace) => void;
  setGateRequest: (g: GateRequest | null) => void;
  setActiveReminder: (r: ReminderItem | null) => void;
  setTelemetry: (t: TelemetryData) => void;
  setWeather: (w: WeatherData) => void;
  setHealthAlert: (h: JarvisState["healthAlert"]) => void;
  setSettings: (s: AppSettingsPayload) => void;
  setDownloadProgress: (d: JarvisState["downloadProgress"]) => void;
}

export const useJarvisStore = create<JarvisState>((set) => ({
  connected: false,
  hudTier: "hud",
  pipelineState: "idle_sentinel",
  micLevel: 0,
  ttsLevel: 0,
  partialTranscript: "",
  finalTranscript: "",
  streamedReplyWords: [],
  lastTurn: null,
  routerTraces: [],
  gateRequest: null,
  activeReminder: null,
  telemetry: null,
  telemetryHistory: [],
  weather: null,
  healthAlert: null,
  settings: null,
  downloadProgress: null,

  setConnected: (connected) => set({ connected }),
  setHudTier: (hudTier) => set({ hudTier }),
  setPipelineState: (pipelineState) => set({ pipelineState }),
  setMicLevel: (micLevel) => set({ micLevel }),
  setTtsLevel: (ttsLevel) => set({ ttsLevel }),
  setPartialTranscript: (partialTranscript) => set({ partialTranscript }),
  setFinalTranscript: (finalTranscript) => set({ finalTranscript }),
  resetReplyWords: () => set({ streamedReplyWords: [] }),
  pushReplyWord: (word) =>
    set((s) => ({ streamedReplyWords: [...s.streamedReplyWords, word] })),
  setLastTurn: (lastTurn) => set({ lastTurn }),
  pushRouterTrace: (tr) =>
    set((s) => ({ routerTraces: [...s.routerTraces.slice(-7), tr] })),
  setGateRequest: (gateRequest) => set({ gateRequest }),
  setActiveReminder: (activeReminder) => set({ activeReminder }),
  setTelemetry: (telemetry) =>
    set((s) => ({
      telemetry,
      telemetryHistory: [...s.telemetryHistory.slice(-29), telemetry.cpu_percent],
    })),
  setWeather: (weather) => set({ weather }),
  setHealthAlert: (healthAlert) => set({ healthAlert }),
  setSettings: (settings) => set({ settings }),
  setDownloadProgress: (downloadProgress) => set({ downloadProgress }),
}));

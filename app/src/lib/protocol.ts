export type WindowRole = "hud" | "workshop" | "gate" | "alert" | "boot";

export type PipelineStateName =
  | "idle_sentinel"
  | "stealth_mic_closed"
  | "listening"
  | "thinking"
  | "speaking"
  | "followup_window"
  | "lockdown"
  | "wake_detected";

export type UICardType =
  | "minimal_speech"
  | "launch_card"
  | "countdown_card"
  | "web_intel_card"
  | "telemetry_card"
  | "loadout_card"
  | "deep_answer_card"
  | "crimson_security_gate";

export type OrbAnimationPreset =
  | "gold_pulse_calm"
  | "tactical_sweep"
  | "chrono_arc"
  | "radar_scan"
  | "deep_synthesis"
  | "crimson_alert";

export interface TurnResult {
  spoken_reply: string;
  ui_card: UICardType;
  orb_animation: OrbAnimationPreset;
  display_markdown: string;
  quick_actions: string[];
  tier: "reflex" | "balanced" | "high_table";
  provider: string;
  model: string;
  latency_ms: number;
  gate_decision: string;
  outcome: string;
  card_payload: Record<string, unknown>;
}

export interface RouterTrace {
  tier: string;
  provider: string;
  model: string;
  phase: "trying" | "completed" | "failed" | "validated";
  status: "pending" | "ok" | "failover" | "invalid";
  latency_ms: number;
  error?: string;
}

export interface GateRequest {
  nonce: string;
  title: string;
  target: string;
  risk: string;
  reason: string;
  action_type: string;
  arm_delay_ms: number;
  timeout_s: number;
}

export interface ReminderItem {
  id: number;
  message: string;
  due_at_utc: string;
  mode: string;
  recurrence: string;
  metadata: Record<string, unknown>;
  is_overdue: boolean;
}

export interface TelemetryData {
  cpu_percent: number;
  ram_percent: number;
  ram_used_gb: number;
  ram_total_gb: number;
  disk_percent: number;
  battery_percent: number | null;
  power_plugged: boolean | null;
  net_up_kbps: number;
  net_down_kbps: number;
}

export interface WeatherData {
  configured: boolean;
  city?: string;
  temp_c?: number;
  humidity?: number;
  wind_kmh?: number;
  condition?: string;
  error?: string;
}

export interface PreferencesPayload {
  assistant_name: string;
  user_callsign: string;
  response_style: "concise" | "detailed" | "tactical";
  hud_accent: "cyan" | "gold" | "emerald" | "crimson";
  auto_sync_wake_word: boolean;
  auto_start_windows: boolean;
  launch_minimized: boolean;
}

export interface AppSettingsPayload {
  background_mode: "always_on_sentinel" | "hotkey_stealth";
  start_with_windows: boolean;
  hair_trigger_mode: boolean;
  followup_window_seconds: number;
  hotkey: string;
  stt_model_size: string;
  voice_id: string;
  mic_device_index: number | null;
  weather_city: string;
  ui_sounds: boolean;
  wake_threshold: number;
  noise_floor: number;
  hud_edge: "right" | "left" | "top";
  onboarding_complete: boolean;
  validated_models: Record<string, string[]>;
  invalid_models: Record<string, string[]>;
  kill_switches: {
    master_lockdown: boolean;
    allow_whitelisted_launch: boolean;
    allow_web_browsing: boolean;
    allow_non_whitelisted_gate: boolean;
    allow_recycle_bin_delete: boolean;
    allow_clipboard_read: boolean;
  };
  router: {
    reflex: { provider: string; model: string };
    balanced: { provider: string; model: string };
    high_table: { provider: string; model: string };
    custom_openai_base_url: string;
  };
  preferences?: PreferencesPayload;
}

import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { PanelRouter } from "../hud/panels/PanelRouter";
import { GateWindow } from "../windows/GateWindow";
import { HudWindow } from "../windows/HudWindow";
import { useJarvisStore } from "../state/store";
import { sidecar } from "../lib/ws";
import type { TurnResult } from "../lib/protocol";

describe("JARVIS Holo Panels", () => {
  it("renders LaunchPanel with resolved path", () => {
    const turn: TurnResult = {
      spoken_reply: "Opening downloads.",
      ui_card: "launch_card",
      orb_animation: "tactical_sweep",
      display_markdown: "",
      quick_actions: [],
      tier: "reflex",
      provider: "gemini",
      model: "gemini-2.5-flash-lite",
      latency_ms: 142,
      gate_decision: "allow_immediate",
      outcome: "launched",
      card_payload: {
        name: "downloads",
        path: "C:\\Users\\gokul\\Downloads",
        status: "Opened Downloads.",
        is_app: false,
      },
    };
    render(<PanelRouter turn={turn} onQuickAction={() => {}} />);
    expect(screen.getByText(/LAUNCH \/\/ downloads/i)).toBeInTheDocument();
    expect(screen.getByText("C:\\Users\\gokul\\Downloads")).toBeInTheDocument();
  });

  it("renders ChronoPanel with countdown clock", () => {
    const future = new Date(Date.now() + 90_000).toISOString();
    const turn: TurnResult = {
      spoken_reply: "Timer set.",
      ui_card: "countdown_card",
      orb_animation: "chrono_arc",
      display_markdown: "",
      quick_actions: [],
      tier: "reflex",
      provider: "local",
      model: "offline",
      latency_ms: 5,
      gate_decision: "no_tool",
      outcome: "reminder_scheduled",
      card_payload: {
        reminder: {
          id: 1,
          message: "Stretch break",
          due_at_utc: future,
          mode: "relative",
          recurrence: "once",
          metadata: {},
          is_overdue: false,
        },
      },
    };
    render(<PanelRouter turn={turn} onQuickAction={() => {}} />);
    expect(screen.getByText("Stretch break")).toBeInTheDocument();
    expect(screen.getByTestId("chrono-countdown").textContent).toMatch(/00:01:/);
  });

  it("renders TelemetryPanel, WebIntelPanel, and LoadoutPanel", async () => {
    const telemTurn: TurnResult = {
      spoken_reply: "Telemetry ready.",
      ui_card: "telemetry_card",
      orb_animation: "tactical_sweep",
      display_markdown: "",
      quick_actions: [],
      tier: "reflex",
      provider: "local",
      model: "offline",
      latency_ms: 4,
      gate_decision: "no_tool",
      outcome: "telemetry_read",
      card_payload: {
        cpu_percent: 24,
        ram_percent: 61,
        ram_used_gb: 9.8,
        ram_total_gb: 16,
        disk_percent: 45,
        battery_percent: 82,
        power_plugged: true,
      },
    };
    const { rerender } = render(<PanelRouter turn={telemTurn} onQuickAction={() => {}} />);
    expect(screen.getByText(/TELEMETRY \/\/ DIAGNOSTICS/i)).toBeInTheDocument();

    const webTurn: TurnResult = {
      ...telemTurn,
      ui_card: "web_intel_card",
      card_payload: {
        query: "best keyboards",
        summary: "Top mechanical keyboards synthesized.",
        sources: [{ title: "RTINGS", domain: "rtings.com", url: "https://www.rtings.com" }],
      },
    };
    rerender(<PanelRouter turn={webTurn} onQuickAction={() => {}} />);
    expect(await screen.findByText("rtings.com")).toBeInTheDocument();

    const loadoutTurn: TurnResult = {
      ...telemTurn,
      ui_card: "loadout_card",
      card_payload: {
        name: "Coding Mode",
        steps: [{ label: "Folder: documents", status: "ok" }],
      },
    };
    rerender(<PanelRouter turn={loadoutTurn} onQuickAction={() => {}} />);
    expect(await screen.findByText(/DEPLOY \/\/ Coding Mode/i)).toBeInTheDocument();
  });
});

describe("HUD Tier State Machine & GateWindow Security Hardening", () => {
  beforeEach(() => {
    useJarvisStore.setState({
      hudTier: "idle",
      pipelineState: "idle_sentinel",
      gateRequest: null,
      healthAlert: null,
      lastTurn: null,
      routerTraces: [],
      streamedReplyWords: [],
      settings: {
        background_mode: "always_on_sentinel",
        start_with_windows: false,
        hair_trigger_mode: false,
        followup_window_seconds: 6,
        hotkey: "<ctrl>+<alt>+w",
        stt_model_size: "base.en",
        voice_id: "jarvis_butler",
        mic_device_index: null,
        weather_city: "",
        ui_sounds: false,
        wake_threshold: 0.6,
        noise_floor: 0.012,
        hud_edge: "right",
        onboarding_complete: true,
        validated_models: {},
        invalid_models: {},
        kill_switches: {
          master_lockdown: false,
          allow_whitelisted_launch: true,
          allow_web_browsing: true,
          allow_non_whitelisted_gate: true,
          allow_recycle_bin_delete: false,
          allow_clipboard_read: false,
        },
        router: {
          reflex: { provider: "gemini", model: "gemini-2.5-flash-lite" },
          balanced: { provider: "gemini", model: "gemini-2.5-flash" },
          high_table: { provider: "gemini", model: "gemini-2.5-pro" },
          custom_openai_base_url: "https://openrouter.ai/api/v1",
        },
      },
    });
  });

  it("expands IdleOrb into HUD and collapses on Escape", () => {
    render(<HudWindow />);
    const orbBtn = screen.getByLabelText("Summon JARVIS HUD");
    fireEvent.click(orbBtn);
    expect(useJarvisStore.getState().hudTier).toBe("hud");
    expect(screen.getByTestId("hud-state-badge")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(useJarvisStore.getState().hudTier).toBe("idle");
  });

  it("GateWindow blocks Enter, Space, and untrusted synthetic clicks", () => {
    const callSpy = vi.spyOn(sidecar, "call").mockResolvedValue({});
    useJarvisStore.setState({
      gateRequest: {
        nonce: "nonce-123",
        title: "Move Folder to Recycle Bin",
        target: "C:\\Users\\gokul\\Documents\\Critical",
        risk: "CRITICAL",
        reason: "Confirmation required.",
        action_type: "trash_item",
        arm_delay_ms: 0,
        timeout_s: 30,
      },
    });

    render(<GateWindow />);
    expect(screen.getByTestId("gate-target-path")).toHaveTextContent(
      "C:\\Users\\gokul\\Documents\\Critical"
    );

    // Keyboard Enter / Space must NOT invoke gate_respond(approve=true)
    fireEvent.keyDown(window, { key: "Enter" });
    fireEvent.keyDown(window, { key: " " });
    fireEvent.keyDown(window, { key: "NumpadEnter" });
    expect(callSpy).not.toHaveBeenCalled();

    // Synthetic JSDOM pointerUp (isTrusted=false) must NOT approve
    const btn = screen.getByTestId("gate-authorize-btn");
    fireEvent.pointerDown(btn, { pointerType: "mouse", button: 0 });
    fireEvent.pointerUp(btn, { pointerType: "mouse", button: 0 });
    expect(callSpy).not.toHaveBeenCalled();

    callSpy.mockRestore();
  });
});

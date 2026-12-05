import React, { useEffect, useState } from "react";
import {
  Activity,
  Clock,
  FolderCheck,
  KeyRound,
  Mic,
  Network,
  Power,
  Shield,
  Sliders,
  X,
} from "lucide-react";
import { useJarvisStore } from "../../state/store";
import { applyHudAccent } from "../../App";
import { closeWindow, openWindow, quitApp } from "../../lib/tauri";
import { sidecar } from "../../lib/ws";
import type { AppSettingsPayload, PreferencesPayload, ReminderItem } from "../../lib/protocol";

type ModuleKey =
  | "vault"
  | "router"
  | "voice"
  | "preferences"
  | "security"
  | "whitelist"
  | "reminders"
  | "audit";

export const WorkshopWindow: React.FC = () => {
  const { connected, settings, setSettings, micLevel, downloadProgress } = useJarvisStore();
  const [activeMod, setActiveMod] = useState<ModuleKey>("vault");
  const [vaultStatus, setVaultStatus] = useState<{
    has_pin: boolean;
    unlocked: boolean;
    providers: Record<string, string>;
  } | null>(null);
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [modelsStatus, setModelsStatus] = useState<{
    vosk_ready: boolean;
    whisper_base_ready: boolean;
    voices: Array<{ voice_id: string; display_name: string; gender: string; installed: boolean }>;
  } | null>(null);
  const [whitelist, setWhitelist] = useState<Array<{ alias: string; path: string; description: string; is_app: boolean }>>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [loadouts, setLoadouts] = useState<Array<{ name: string; description: string }>>([]);
  const [audit, setAudit] = useState<Array<Record<string, unknown>>>([]);
  const [note, setNote] = useState("");
  const [prefsDraft, setPrefsDraft] = useState<PreferencesPayload>({
    assistant_name: "Hermes",
    user_callsign: "Sir",
    response_style: "tactical",
    hud_accent: "cyan",
    auto_sync_wake_word: true,
    auto_start_windows: false,
    launch_minimized: false,
  });

  const loadAll = async () => {
    try {
      const [sRes, vRes, mRes, wRes, rRes, lRes, aRes] = await Promise.all([
        sidecar.call<{ settings: AppSettingsPayload }>("settings.get"),
        sidecar.call<{ has_pin: boolean; unlocked: boolean; providers: Record<string, string> }>("vault.status"),
        sidecar.call<typeof modelsStatus>("models.status"),
        sidecar.call<{ entries: typeof whitelist }>("whitelist.list"),
        sidecar.call<{ reminders: ReminderItem[] }>("reminders.list"),
        sidecar.call<{ loadouts: typeof loadouts }>("loadouts.list"),
        sidecar.call<{ entries: typeof audit }>("audit.list", { limit: 60 }),
      ]);
      setSettings(sRes.settings);
      if (sRes.settings.preferences) {
        setPrefsDraft(sRes.settings.preferences);
      }
      setVaultStatus(vRes);
      setModelsStatus(mRes);
      setWhitelist(wRes.entries);
      setReminders(rRes.reminders);
      setLoadouts(lRes.loadouts);
      setAudit(aRes.entries);
    } catch {
      // ignore if offline
    }
  };

  useEffect(() => {
    if (connected) {
      void loadAll();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected]);

  const updateSettingsPatch = async (patch: Record<string, unknown>) => {
    const res = await sidecar.call<{ settings: AppSettingsPayload }>("settings.set", patch);
    setSettings(res.settings);
    setNote("Settings encrypted & applied.");
  };

  const rail: Array<{ id: ModuleKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { id: "vault", label: "VAULT", icon: KeyRound },
    { id: "router", label: "ROUTER", icon: Network },
    { id: "voice", label: "VOICE LAB", icon: Mic },
    { id: "preferences", label: "PREFERENCES", icon: Sliders },
    { id: "security", label: "SECURITY", icon: Shield },
    { id: "whitelist", label: "WHITELIST", icon: FolderCheck },
    { id: "reminders", label: "CHRONO", icon: Clock },
    { id: "audit", label: "AUDIT", icon: Activity },
  ];

  return (
    <div className="w-screen h-screen p-2 flex items-center justify-center">
      <div className="w-full h-full holo-glass-deep holo-brackets rounded-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div data-tauri-drag-region className="flex items-center justify-between px-5 py-3 border-b border-[#00E5FF]/25 cursor-move">
          <div>
            <span className="font-orbitron text-sm text-[#00E5FF] tracking-widest">
              STARK WORKSHOP // CONTROL CENTER
            </span>
            {note && <span className="ml-4 text-xs font-mono-tech text-[#00E5FF]/80">{note}</span>}
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void openWindow("boot")} className="holo-btn px-3 py-1 rounded text-xs font-mono-tech">
              Boot Calibration
            </button>
            <button type="button" onClick={() => void quitApp()} className="holo-btn-threat px-3 py-1 rounded text-xs font-orbitron flex items-center gap-1">
              <Power className="w-3.5 h-3.5" /> Quit App
            </button>
            <button type="button" onClick={() => void closeWindow("workshop")} className="holo-btn p-1.5 rounded">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex flex-1 min-h-0">
          {/* Left Hex Rail */}
          <aside className="w-44 border-r border-[#00E5FF]/20 p-3 flex flex-col gap-2 bg-[#02070B]/45">
            {rail.map((item) => {
              const Icon = item.icon;
              const active = activeMod === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveMod(item.id)}
                  className={`flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-xs font-orbitron border transition-all cursor-pointer ${
                    active
                      ? "border-[#00E5FF] bg-[#00E5FF]/20 text-[#E6FBFF] shadow-[0_0_12px_rgba(0,229,255,0.3)]"
                      : "border-[#00E5FF]/15 text-[#E6FBFF]/60 hover:border-[#00E5FF]/45"
                  }`}
                >
                  <Icon className="w-4 h-4 text-[#00E5FF]" />
                  {item.label}
                </button>
              );
            })}
          </aside>

          {/* Main Content */}
          <main className="flex-1 p-5 overflow-y-auto space-y-4">
            {activeMod === "vault" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-orbitron text-sm text-[#00E5FF]">ENCRYPTED CREDENTIAL CORES (DPAPI + AES-256-GCM)</h2>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono-tech text-[#00E5FF]">
                      {vaultStatus?.unlocked ? "CORES UNSEALED" : "PIN LOCKED"}
                    </span>
                    <button
                      type="button"
                      onClick={async () => {
                        const pin = window.prompt("Enter Vault PIN to unlock:");
                        if (pin !== null) {
                          const res = await sidecar.call<{ unlocked: boolean }>("vault.unlock", { pin });
                          setNote(res.unlocked ? "Vault unlocked." : "Incorrect PIN.");
                          await loadAll();
                        }
                      }}
                      className="holo-btn px-2.5 py-1 rounded text-[11px] font-mono-tech"
                    >
                      Unlock PIN
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        const pin = window.prompt("Set new Vault PIN (leave blank to clear PIN):");
                        if (pin !== null) {
                          await sidecar.call("vault.set_pin", { pin: pin.trim() || null });
                          setNote(pin.trim() ? "Vault PIN updated." : "Vault PIN cleared.");
                          await loadAll();
                        }
                      }}
                      className="holo-btn px-2.5 py-1 rounded text-[11px] font-mono-tech"
                    >
                      Set / Clear PIN
                    </button>
                  </div>
                </div>
                {Object.entries(vaultStatus?.providers ?? {}).map(([prov, masked]) => (
                  <div key={prov} className="holo-glass rounded-xl p-3 flex items-center gap-3">
                    <span className="w-28 font-orbitron text-xs uppercase text-[#00E5FF]">{prov}</span>
                    <input
                      type="password"
                      value={keyDrafts[prov] ?? ""}
                      onChange={(e) => setKeyDrafts({ ...keyDrafts, [prov]: e.target.value })}
                      placeholder={masked ? `Sealed (${masked})` : "Paste API key to seal..."}
                      className="flex-1 bg-[#02070B] border border-[#00E5FF]/30 rounded px-3 py-1.5 text-xs font-mono-tech text-[#E6FBFF]"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        const val = (keyDrafts[prov] ?? "").trim();
                        if (!val) return;
                        await sidecar.call("vault.set", { provider: prov, api_key: val });
                        setKeyDrafts({ ...keyDrafts, [prov]: "" });
                        await loadAll();
                        setNote(`Sealed ${prov} key in vault.enc`);
                      }}
                      className="holo-btn px-3 py-1.5 rounded text-xs font-orbitron"
                    >
                      Seal Key
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await sidecar.call("vault.clear", { provider: prov });
                        await loadAll();
                      }}
                      className="holo-btn-threat px-3 py-1.5 rounded text-xs"
                    >
                      Clear
                    </button>
                  </div>
                ))}
              </div>
            )}

            {activeMod === "router" && settings && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h2 className="font-orbitron text-sm text-[#00E5FF]">3-TIER NEURAL ROUTER &amp; AUTO-MAP</h2>
                  <div className="flex gap-2">
                    {(["gemini", "groq", "openrouter"] as const).map((p) => (
                      <button
                        key={p}
                        type="button"
                        onClick={async () => {
                          try {
                            await sidecar.call("router.validate_automap", { provider: p, apply_slots: true });
                            await loadAll();
                            setNote(`Validated & auto-mapped ${p}`);
                          } catch (err) {
                            setNote(String(err));
                          }
                        }}
                        className="holo-btn px-3 py-1.5 rounded text-xs font-mono-tech"
                      >
                        Validate {p.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </div>
                {(["reflex", "balanced", "high_table"] as const).map((tierKey) => {
                  const slot = settings.router[tierKey];
                  const bad = settings.invalid_models?.[slot.provider]?.includes(slot.model);
                  const validList = settings.validated_models?.[slot.provider] ?? [];
                  return (
                    <div
                      key={tierKey}
                      className={`rounded-xl p-4 border ${
                        bad ? "border-[#FF2E4D] bg-[#FF2E4D]/10" : "holo-glass"
                      } flex items-center justify-between gap-4`}
                    >
                      <div>
                        <div className="font-orbitron text-xs text-[#00E5FF] uppercase">{tierKey} TIER</div>
                        {bad && <div className="text-[11px] font-mono-tech text-[#FF2E4D]">404 INVALID MODEL FLAGGED</div>}
                      </div>
                      <div className="flex items-center gap-2">
                        <select
                          value={slot.provider}
                          onChange={(e) =>
                            void updateSettingsPatch({
                              router: { ...settings.router, [tierKey]: { ...slot, provider: e.target.value } },
                            })
                          }
                          className="bg-[#02070B] border border-[#00E5FF]/35 rounded px-2.5 py-1.5 text-xs font-mono-tech"
                        >
                          {["gemini", "groq", "openrouter", "openai_compat"].map((p) => (
                            <option key={p} value={p}>{p}</option>
                          ))}
                        </select>
                        <input
                          type="text"
                          list={`models-${tierKey}`}
                          value={slot.model}
                          onChange={(e) =>
                            void updateSettingsPatch({
                              router: { ...settings.router, [tierKey]: { ...slot, model: e.target.value } },
                            })
                          }
                          className="w-64 bg-[#02070B] border border-[#00E5FF]/35 rounded px-2.5 py-1.5 text-xs font-mono-tech"
                        />
                        <datalist id={`models-${tierKey}`}>
                          {validList.map((m: string) => (
                            <option key={m} value={m} />
                          ))}
                        </datalist>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {activeMod === "voice" && settings && (
              <div className="space-y-4">
                <h2 className="font-orbitron text-sm text-[#00E5FF]">VOICE LAB &amp; WAKE CALIBRATION</h2>
                <div className="grid grid-cols-2 gap-3">
                  {modelsStatus?.voices.map((v) => {
                    const selected = settings.voice_id === v.voice_id;
                    return (
                      <div
                        key={v.voice_id}
                        className={`rounded-xl p-3 border ${
                          selected ? "border-[#00E5FF] bg-[#00E5FF]/15" : "holo-glass"
                        } flex flex-col justify-between gap-2`}
                      >
                        <div className="flex justify-between items-center">
                          <span className="text-xs font-bold text-[#E6FBFF]">{v.display_name}</span>
                          <span className={`text-[10px] font-mono-tech ${v.installed ? "text-[#00E5FF]" : "text-[#FFB020]"}`}>
                            {v.installed ? "NEURAL READY" : "SAPI / DOWNLOAD"}
                          </span>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => void updateSettingsPatch({ voice_id: v.voice_id })}
                            className="holo-btn px-2.5 py-1 rounded text-[11px]"
                          >
                            Select
                          </button>
                          <button
                            type="button"
                            onClick={() => void sidecar.call("voice.preview", { voice_id: v.voice_id })}
                            className="holo-btn px-2.5 py-1 rounded text-[11px]"
                          >
                            Preview
                          </button>
                          {!v.installed && (
                            <button
                              type="button"
                              onClick={() => void sidecar.call("models.download", { kind: "voice", target: v.voice_id }).then(loadAll)}
                              className="holo-btn-amber px-2.5 py-1 rounded text-[11px]"
                            >
                              Download
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
                <div className="holo-glass rounded-xl p-3 flex items-center justify-between gap-4">
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={settings.hair_trigger_mode}
                      onChange={(e) => void updateSettingsPatch({ hair_trigger_mode: e.target.checked })}
                    />
                    Hair-Trigger Wake Mode (bare &quot;John&quot; / &quot;Wick&quot;)
                  </label>
                  <label className="flex items-center gap-2 text-xs font-mono-tech">
                    <span>Follow-Up: {settings.followup_window_seconds}s</span>
                    <input
                      type="range"
                      min={0}
                      max={15}
                      step={1}
                      value={settings.followup_window_seconds}
                      onChange={(e) =>
                        void updateSettingsPatch({ followup_window_seconds: Number(e.target.value) })
                      }
                    />
                  </label>
                  <div className="w-32 h-2 bg-[#00E5FF]/15 rounded overflow-hidden">
                    <div className="h-full bg-[#00E5FF]" style={{ width: `${Math.round(micLevel * 100)}%` }} />
                  </div>
                </div>
                {downloadProgress && (
                  <div className="text-xs font-mono-tech text-[#00E5FF]">
                    {downloadProgress.message} ({downloadProgress.percent}%)
                  </div>
                )}
              </div>
            )}

            {activeMod === "security" && settings && (
              <div className="space-y-3">
                <h2 className="font-orbitron text-sm text-[#00E5FF]">CRITICAL KILL-SWITCHES &amp; BACKGROUND MODE</h2>
                <div className="holo-glass rounded-xl p-4 space-y-2.5 text-xs">
                  <label className="flex items-center gap-2 text-[#FF2E4D] font-bold">
                    <input
                      type="checkbox"
                      checked={settings.kill_switches.master_lockdown}
                      onChange={(e) =>
                        void updateSettingsPatch({ kill_switches: { master_lockdown: e.target.checked } })
                      }
                    />
                    EXCOMMUNICADO MASTER LOCKDOWN (Halts Mic &amp; Blocks All Tools)
                  </label>
                  {(
                    [
                      ["allow_whitelisted_launch", "Allow Whitelisted App & Folder Launch"],
                      ["allow_web_browsing", "Allow Web Browsing & Synthesis"],
                      ["allow_non_whitelisted_gate", "Allow Non-Whitelisted Path Requests (via Mouse Gate)"],
                      ["allow_recycle_bin_delete", "Allow Move-to-Recycle-Bin (via Mouse Gate; OFF by default)"],
                      ["allow_clipboard_read", "Allow Opt-In Clipboard Reading"],
                    ] as const
                  ).map(([k, lbl]) => (
                    <label key={k} className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={settings.kill_switches[k]}
                        onChange={(e) =>
                          void updateSettingsPatch({ kill_switches: { [k]: e.target.checked } })
                        }
                      />
                      {lbl}
                    </label>
                  ))}
                </div>
                <div className="holo-glass rounded-xl p-4 flex items-center gap-4 text-xs flex-wrap">
                  <span>Background Mode:</span>
                  <select
                    value={settings.background_mode}
                    onChange={(e) => void updateSettingsPatch({ background_mode: e.target.value })}
                    className="bg-[#02070B] border border-[#00E5FF]/35 rounded px-2.5 py-1 font-mono-tech"
                  >
                    <option value="always_on_sentinel">Always-On Sentinel (Mic Wake Active)</option>
                    <option value="hotkey_stealth">Hotkey-Only Stealth (Mic Closed)</option>
                  </select>
                  <span>Weather City:</span>
                  <input
                    type="text"
                    defaultValue={settings.weather_city}
                    onBlur={(e) => void updateSettingsPatch({ weather_city: e.target.value })}
                    placeholder="City name for Full HUD"
                    className="bg-[#02070B] border border-[#00E5FF]/35 rounded px-3 py-1 font-mono-tech"
                  />
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={settings.ui_sounds}
                      onChange={(e) => void updateSettingsPatch({ ui_sounds: e.target.checked })}
                    />
                    HUD Sound Effects
                  </label>
                </div>
              </div>
            )}

            {activeMod === "whitelist" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-orbitron text-sm text-[#00E5FF]">WHITELISTED TARGETS</h2>
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await sidecar.call<{ discovered: Array<{ name: string; raw_path: string; is_app: boolean; category: string }> }>("whitelist.scan");
                      for (const item of res.discovered.slice(0, 15)) {
                        await sidecar.call("whitelist.add", {
                          alias: item.name,
                          raw_path: item.raw_path,
                          is_app: item.is_app,
                          description: item.category,
                        });
                      }
                      await loadAll();
                    }}
                    className="holo-btn px-3 py-1.5 rounded text-xs font-orbitron"
                  >
                    Scan Start Menu &amp; Folders
                  </button>
                </div>
                <div className="space-y-1.5">
                  {whitelist.map((w) => (
                    <div key={`${w.is_app}-${w.alias}`} className="holo-glass rounded-lg px-3 py-2 flex items-center justify-between text-xs font-mono-tech">
                      <div>
                        <span className="text-[#00E5FF] font-bold">{w.alias}</span>
                        <span className="text-[#E6FBFF]/60 ml-3">{w.path}</span>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await sidecar.call("whitelist.remove", { alias: w.alias, is_app: w.is_app });
                          await loadAll();
                        }}
                        className="holo-btn-threat px-2 py-0.5 rounded text-[11px]"
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeMod === "reminders" && (
              <div className="space-y-4">
                <h2 className="font-orbitron text-sm text-[#00E5FF]">REMINDERS &amp; TACTICAL LOADOUTS</h2>
                <div className="space-y-2">
                  {reminders.map((r) => (
                    <div key={r.id} className="holo-glass rounded-lg px-3 py-2 flex items-center justify-between text-xs">
                      <span>{r.message}</span>
                      <button
                        type="button"
                        onClick={async () => {
                          await sidecar.call("reminders.cancel", { id: r.id });
                          await loadAll();
                        }}
                        className="holo-btn-threat px-2 py-0.5 rounded"
                      >
                        Cancel
                      </button>
                    </div>
                  ))}
                </div>
                <div className="space-y-2 pt-2">
                  {loadouts.map((l) => (
                    <div key={l.name} className="holo-glass rounded-lg px-3 py-2 flex items-center justify-between text-xs">
                      <div>
                        <div className="text-[#00E5FF] font-bold">{l.name}</div>
                        <div className="text-[#E6FBFF]/65">{l.description}</div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void sidecar.call("loadouts.deploy", { name: l.name })}
                        className="holo-btn px-3 py-1 rounded font-orbitron"
                      >
                        Deploy
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeMod === "preferences" && (
              <div className="space-y-4">
                <h2 className="font-orbitron text-sm text-[#00E5FF]">PREFERENCES &amp; PERSONALIZATION</h2>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="holo-glass rounded-lg p-3 flex flex-col gap-1.5">
                    <span className="font-orbitron text-[11px] text-[#00E5FF]">Assistant Name</span>
                    <input
                      type="text"
                      aria-label="Assistant Name"
                      value={prefsDraft.assistant_name}
                      onChange={(e) => setPrefsDraft({ ...prefsDraft, assistant_name: e.target.value })}
                      className="bg-[#02070B]/80 border border-[#00E5FF]/30 rounded px-2.5 py-1.5 text-[#E6FBFF] outline-none focus:border-[#00E5FF]"
                    />
                  </label>
                  <label className="holo-glass rounded-lg p-3 flex flex-col gap-1.5">
                    <span className="font-orbitron text-[11px] text-[#00E5FF]">User Callsign</span>
                    <input
                      type="text"
                      aria-label="User Callsign"
                      value={prefsDraft.user_callsign}
                      onChange={(e) => setPrefsDraft({ ...prefsDraft, user_callsign: e.target.value })}
                      className="bg-[#02070B]/80 border border-[#00E5FF]/30 rounded px-2.5 py-1.5 text-[#E6FBFF] outline-none focus:border-[#00E5FF]"
                    />
                  </label>
                </div>

                <div className="holo-glass rounded-lg p-3 space-y-2 text-xs">
                  <div className="font-orbitron text-[11px] text-[#00E5FF]">Response Style</div>
                  <div className="flex gap-2">
                    {(
                      [
                        ["concise", "Concise"],
                        ["detailed", "Detailed"],
                        ["tactical", "Tactical-JARVIS"],
                      ] as const
                    ).map(([val, label]) => (
                      <button
                        key={val}
                        type="button"
                        onClick={() => setPrefsDraft({ ...prefsDraft, response_style: val })}
                        className={`px-3 py-1.5 rounded border font-mono-tech cursor-pointer ${
                          prefsDraft.response_style === val
                            ? "border-[#00E5FF] bg-[#00E5FF]/20 text-[#E6FBFF]"
                            : "border-[#00E5FF]/25 text-[#E6FBFF]/65"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="holo-glass rounded-lg p-3 space-y-2 text-xs">
                  <div className="font-orbitron text-[11px] text-[#00E5FF]">HUD Accent Theme</div>
                  <div className="flex gap-2">
                    {(
                      [
                        ["cyan", "Cyan", "#00e5ff"],
                        ["gold", "Gold", "#f59e0b"],
                        ["emerald", "Emerald", "#10b981"],
                        ["crimson", "Crimson", "#f43f5e"],
                      ] as const
                    ).map(([val, label, hex]) => (
                      <button
                        key={val}
                        type="button"
                        onClick={() => setPrefsDraft({ ...prefsDraft, hud_accent: val })}
                        className={`px-3 py-1.5 rounded border flex items-center gap-2 font-mono-tech cursor-pointer ${
                          prefsDraft.hud_accent === val
                            ? "border-[#E6FBFF] bg-white/10 text-[#E6FBFF]"
                            : "border-white/15 text-[#E6FBFF]/65"
                        }`}
                      >
                        <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: hex }} />
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="holo-glass rounded-lg p-3 space-y-2.5 text-xs">
                  <label className="flex items-center justify-between cursor-pointer">
                    <span>Auto-sync wake word (&quot;hey &lt;name&gt;&quot;)</span>
                    <input
                      type="checkbox"
                      checked={prefsDraft.auto_sync_wake_word}
                      onChange={(e) => setPrefsDraft({ ...prefsDraft, auto_sync_wake_word: e.target.checked })}
                    />
                  </label>
                  <label className="flex items-center justify-between cursor-pointer">
                    <span>Auto-start on Windows login</span>
                    <input
                      type="checkbox"
                      checked={prefsDraft.auto_start_windows}
                      onChange={(e) => setPrefsDraft({ ...prefsDraft, auto_start_windows: e.target.checked })}
                    />
                  </label>
                  <label className="flex items-center justify-between cursor-pointer">
                    <span>Launch minimized to system tray</span>
                    <input
                      type="checkbox"
                      checked={prefsDraft.launch_minimized}
                      onChange={(e) => setPrefsDraft({ ...prefsDraft, launch_minimized: e.target.checked })}
                    />
                  </label>
                </div>

                <button
                  type="button"
                  onClick={async () => {
                    const res = await sidecar.call<{ preferences: PreferencesPayload }>("set_preferences", {
                      preferences: prefsDraft,
                    });
                    if (res?.preferences) {
                      setPrefsDraft(res.preferences);
                      applyHudAccent(res.preferences.hud_accent);
                      if (settings) {
                        setSettings({ ...settings, preferences: res.preferences });
                      }
                    }
                    setNote("Preferences saved & applied live.");
                  }}
                  className="holo-btn px-4 py-2 rounded font-orbitron text-xs"
                >
                  Save Preferences
                </button>
              </div>
            )}

            {activeMod === "audit" && (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="font-orbitron text-sm text-[#00E5FF]">SECURITY &amp; ROUTER AUDIT LEDGER</h2>
                  <button type="button" onClick={() => void loadAll()} className="holo-btn px-3 py-1 rounded text-xs">
                    Refresh
                  </button>
                </div>
                {audit.map((a, idx) => (
                  <div key={idx} className="holo-glass rounded-lg px-3 py-2 text-[11px] font-mono-tech flex items-center justify-between gap-2">
                    <span className="truncate flex-1 text-[#E6FBFF]">{String(a.input_summary)}</span>
                    <span className="text-[#00E5FF]">{String(a.tier)}</span>
                    <span className="text-[#E6FBFF]/65">{String(a.provider)}/{String(a.model)}</span>
                    <span className={String(a.gate_decision) === "hard_deny" ? "text-[#FF2E4D]" : "text-[#00E5FF]"}>
                      {String(a.gate_decision)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </main>
        </div>
      </div>
    </div>
  );
};

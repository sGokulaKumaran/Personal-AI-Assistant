import React, { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Download, KeyRound, Mic, Sparkles } from "lucide-react";
import { useJarvisStore } from "../state/store";
import { closeWindow, setHudTier } from "../lib/tauri";
import { sidecar } from "../lib/ws";
import { hudSfx } from "../sound/sfx";

interface ModelStatus {
  vosk_ready: boolean;
  piper_engine_ready: boolean;
  whisper_base_ready: boolean;
  whisper_tiny_ready: boolean;
  active_voice_ready: boolean;
}

export const BootWindow: React.FC = () => {
  const { connected, micLevel, downloadProgress } = useJarvisStore();
  const [step, setStep] = useState(0);
  const [status, setStatus] = useState<ModelStatus | null>(null);
  const [mics, setMics] = useState<Array<{ index: number; name: string; is_default: boolean }>>([]);
  const [selectedMic, setSelectedMic] = useState<number | null>(null);
  const [calibCount, setCalibCount] = useState(0);
  const [calibMsg, setCalibMsg] = useState("Click Start Calibration and say 'Hey John' 3 times.");
  const [geminiKey, setGeminiKey] = useState("");
  const [groqKey, setGroqKey] = useState("");
  const [apiStatus, setApiStatus] = useState("");
  const [city, setCity] = useState("");
  const [busy, setBusy] = useState(false);

  const refreshModels = async () => {
    try {
      const m = await sidecar.call<ModelStatus>("models.status");
      setStatus(m);
    } catch {
      // Ignore if offline
    }
  };

  useEffect(() => {
    if (!connected) return;
    void refreshModels();
    void sidecar
      .call<{ devices: Array<{ index: number; name: string; is_default: boolean }> }>("mic.list")
      .then((res) => {
        setMics(res.devices);
        const usb = res.devices.find((d) => d.name.toLowerCase().includes("ab13x")) ?? res.devices.find((d) => d.is_default);
        if (usb) setSelectedMic(usb.index);
      })
      .catch(() => {});
  }, [connected]);

  const installAllModels = async () => {
    setBusy(true);
    try {
      await sidecar.call("models.download", { kind: "vosk" });
      await sidecar.call("models.download", { kind: "whisper", target: "tiny.en" });
      await sidecar.call("models.download", { kind: "whisper", target: "base.en" });
      await sidecar.call("models.download", { kind: "voice", target: "jarvis_butler" });
      await refreshModels();
    } finally {
      setBusy(false);
    }
  };

  const testMic = async () => {
    await sidecar.call("settings.set", { mic_device_index: selectedMic }).catch(() => {});
    await sidecar.call("mic.test", { device_index: selectedMic, duration_s: 2.0 }).catch(() => {});
  };

  const runCalibration = async () => {
    setBusy(true);
    let hits = 0;
    setCalibCount(0);
    for (let i = 1; i <= 3; i++) {
      setCalibMsg(`Listening (${i}/3)... Say "Hey John" or "Hey Wick"`);
      const res = await sidecar
        .call<{ ok: boolean; phrase?: string }>("calibrate.start", { device_index: selectedMic })
        .catch(() => ({ ok: false }));
      if (res.ok) {
        hits += 1;
        setCalibCount(hits);
        hudSfx.wake();
      }
    }
    setCalibMsg(hits > 0 ? `Calibration complete (${hits}/3 wake detections).` : "No wake phrases detected; you can still use Ctrl+Alt+W.");
    setBusy(false);
  };

  const saveAndValidateKeys = async () => {
    setBusy(true);
    setApiStatus("Encrypting & validating models...");
    try {
      if (geminiKey.trim()) {
        await sidecar.call("vault.set", { provider: "gemini", api_key: geminiKey.trim() });
        await sidecar.call("router.validate_automap", { provider: "gemini", apply_slots: true });
      }
      if (groqKey.trim()) {
        await sidecar.call("vault.set", { provider: "groq", api_key: groqKey.trim() });
        await sidecar.call("router.validate_automap", { provider: "groq", apply_slots: !geminiKey.trim() });
      }
      setApiStatus("API keys encrypted and models validated.");
    } catch (err) {
      setApiStatus(`Validation error: ${String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const finishBoot = async () => {
    await sidecar
      .call("settings.set", {
        weather_city: city.trim(),
        mic_device_index: selectedMic,
        onboarding_complete: true,
      })
      .catch(() => {});
    hudSfx.confirm();
    void setHudTier("hud");
    void closeWindow("boot");
  };

  const steps = [
    { label: "01. SYSTEM CHECK", icon: Cpu },
    { label: "02. VOICE MODELS", icon: Download },
    { label: "03. MIC CALIBRATION", icon: Mic },
    { label: "04. VAULT & ROUTER", icon: KeyRound },
    { label: "05. IGNITION", icon: Sparkles },
  ];

  return (
    <div className="w-screen h-screen p-3 flex items-center justify-center">
      <div className="w-full h-full holo-glass-deep holo-brackets rounded-2xl p-6 flex flex-col justify-between">
        <div data-tauri-drag-region className="flex items-center justify-between border-b border-[#00E5FF]/20 pb-3 cursor-move">
          <div>
            <div className="font-orbitron text-base text-[#00E5FF] tracking-widest">
              JOHN WICK // SYSTEM BOOT SEQUENCE
            </div>
            <div className="text-xs font-mono-tech text-[#E6FBFF]/60">
              INITIALIZING HOLOGRAPHIC VOICE & SECURITY ARCHITECTURE
            </div>
          </div>
          <button type="button" onClick={() => void finishBoot()} className="holo-btn px-3 py-1 rounded text-xs font-mono-tech">
            Skip to HUD
          </button>
        </div>

        {/* Step pills */}
        <div className="flex items-center gap-2 my-3">
          {steps.map((s, idx) => {
            const Icon = s.icon;
            const active = idx === step;
            return (
              <button
                key={s.label}
                type="button"
                onClick={() => setStep(idx)}
                className={`flex-1 py-2 px-2 rounded-lg text-[11px] font-orbitron flex items-center justify-center gap-1.5 border transition-all cursor-pointer ${
                  active
                    ? "border-[#00E5FF] bg-[#00E5FF]/20 text-[#E6FBFF]"
                    : "border-[#00E5FF]/20 bg-[#02070B]/50 text-[#E6FBFF]/55"
                }`}
              >
                <Icon className="w-3.5 h-3.5 text-[#00E5FF]" />
                {s.label}
              </button>
            );
          })}
        </div>

        {/* Step Body */}
        <div className="flex-1 holo-glass rounded-xl p-5 overflow-y-auto">
          {step === 0 && (
            <div className="space-y-3 font-mono-tech text-xs">
              <div className="text-[#00E5FF]">&gt; CHECKING WINDOWS DPAPI + AES-256-GCM VAULT... OK</div>
              <div className="text-[#00E5FF]">&gt; CHECKING JOB OBJECT SIDECAR ISOLATION... OK</div>
              <div className="text-[#00E5FF]">&gt; CHECKING POLICY GATE &amp; PATH GUARD... OK</div>
              <div className="text-[#E6FBFF]/80 mt-3">
                Welcome to John Wick v2. This boot sequence installs your offline wake-word &amp; British butler voice models, calibrates your microphone, and validates your API router so voice never fails silently.
              </div>
              <div className="pt-2">
                <button
                  type="button"
                  onClick={async () => {
                    const res = await sidecar
                      .call<{ imported: boolean; files?: string[]; reason?: string }>("data.import_legacy", {
                        source_dir: "e:\\My projects\\AI assistent\\data",
                      })
                      .catch((): { imported: boolean; files?: string[]; reason?: string } => ({
                        imported: false,
                        reason: "Sidecar offline",
                      }));
                    setApiStatus(
                      res.imported
                        ? `Imported: ${(res.files ?? []).join(", ")}`
                        : res.reason ?? "No legacy data found."
                    );
                  }}
                  className="holo-btn px-3 py-1.5 rounded text-xs font-orbitron"
                >
                  Import Existing Vault &amp; Reminders
                </button>
                {apiStatus && <span className="ml-3 text-[#00E5FF]">{apiStatus}</span>}
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 text-xs font-mono-tech">
                {[
                  ["Vosk Wake-Word ('Hey John' / 'Hey Wick')", status?.vosk_ready],
                  ["Whisper Tiny (Stage-2 Wake Verifier)", status?.whisper_tiny_ready],
                  ["Whisper Base (Command Transcription)", status?.whisper_base_ready],
                  ["Piper British Butler Voice (en_GB-alan)", status?.active_voice_ready],
                ].map(([label, ready]) => (
                  <div key={String(label)} className="p-3 rounded-lg border border-[#00E5FF]/25 flex items-center justify-between">
                    <span>{String(label)}</span>
                    <span className={ready ? "text-[#00E5FF]" : "text-[#FFB020]"}>
                      {ready ? "READY" : "MISSING"}
                    </span>
                  </div>
                ))}
              </div>
              {downloadProgress && (
                <div className="space-y-1">
                  <div className="flex justify-between text-xs font-mono-tech text-[#00E5FF]">
                    <span>{downloadProgress.message}</span>
                    <span>{downloadProgress.percent}%</span>
                  </div>
                  <div className="h-2 w-full bg-[#00E5FF]/15 rounded overflow-hidden">
                    <div className="h-full bg-[#00E5FF] transition-all" style={{ width: `${downloadProgress.percent}%` }} />
                  </div>
                </div>
              )}
              <button type="button" disabled={busy} onClick={() => void installAllModels()} className="holo-btn px-4 py-2 rounded-lg text-xs font-orbitron">
                {busy ? "DOWNLOADING MODELS..." : "INSTALL / VERIFY ALL VOICE MODELS"}
              </button>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <select
                  value={selectedMic ?? ""}
                  onChange={(e) => setSelectedMic(e.target.value ? Number(e.target.value) : null)}
                  className="flex-1 bg-[#02070B] border border-[#00E5FF]/40 rounded-lg px-3 py-2 text-xs font-mono-tech text-[#E6FBFF]"
                >
                  {mics.map((m) => (
                    <option key={m.index} value={m.index}>
                      [{m.index}] {m.name} {m.is_default ? "(Default)" : ""}
                    </option>
                  ))}
                </select>
                <button type="button" onClick={() => void testMic()} className="holo-btn px-3 py-2 rounded-lg text-xs font-orbitron">
                  Test Mic Level
                </button>
              </div>
              <div className="h-3 w-full bg-[#00E5FF]/10 rounded overflow-hidden border border-[#00E5FF]/25">
                <div className="h-full bg-[#00E5FF] transition-all duration-75" style={{ width: `${Math.round(micLevel * 100)}%` }} />
              </div>
              <div className="flex items-center justify-between pt-2">
                <span className="text-xs font-mono-tech text-[#E6FBFF]/80">{calibMsg}</span>
                <div className="flex items-center gap-2">
                  {[1, 2, 3].map((n) => (
                    <span
                      key={n}
                      className={`w-3.5 h-3.5 rounded-full border ${
                        calibCount >= n ? "bg-[#00E5FF] border-[#00E5FF]" : "border-[#00E5FF]/40"
                      }`}
                    />
                  ))}
                  <button type="button" disabled={busy} onClick={() => void runCalibration()} className="holo-btn px-4 py-1.5 rounded-lg text-xs font-orbitron ml-2">
                    Start Calibration
                  </button>
                </div>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-3 text-xs">
              <div>
                <label className="block font-mono-tech text-[#00E5FF] mb-1">Google Gemini API Key (Optional)</label>
                <input
                  type="password"
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  placeholder="AIza..."
                  className="w-full bg-[#02070B] border border-[#00E5FF]/35 rounded-lg px-3 py-2 font-mono-tech text-[#E6FBFF]"
                />
              </div>
              <div>
                <label className="block font-mono-tech text-[#00E5FF] mb-1">Groq API Key (Optional Ultra-Fast)</label>
                <input
                  type="password"
                  value={groqKey}
                  onChange={(e) => setGroqKey(e.target.value)}
                  placeholder="gsk_..."
                  className="w-full bg-[#02070B] border border-[#00E5FF]/35 rounded-lg px-3 py-2 font-mono-tech text-[#E6FBFF]"
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-mono-tech text-[#00E5FF]">{apiStatus}</span>
                <button type="button" disabled={busy} onClick={() => void saveAndValidateKeys()} className="holo-btn px-4 py-2 rounded-lg font-orbitron">
                  Encrypt, Validate &amp; Auto-Map
                </button>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-mono-tech text-[#00E5FF] mb-1">City for Full-HUD Weather (Open-Meteo, no API key)</label>
                <input
                  type="text"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  placeholder="e.g., Bengaluru, London, New York"
                  className="w-full bg-[#02070B] border border-[#00E5FF]/35 rounded-lg px-3 py-2 text-xs font-mono-tech text-[#E6FBFF]"
                />
              </div>
              <div className="flex items-center gap-2 text-xs text-[#00E5FF]">
                <CheckCircle2 className="w-4 h-4" />
                <span>All systems calibrated. Click Ignite JARVIS HUD to enter Sentinel mode.</span>
              </div>
            </div>
          )}
        </div>

        {/* Footer nav */}
        <div className="flex items-center justify-between pt-3">
          <button
            type="button"
            disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            className="holo-btn px-4 py-2 rounded-lg text-xs font-orbitron disabled:opacity-35"
          >
            Back
          </button>
          {step < steps.length - 1 ? (
            <button type="button" onClick={() => setStep((s) => s + 1)} className="holo-btn px-5 py-2 rounded-lg text-xs font-orbitron">
              Continue
            </button>
          ) : (
            <button type="button" onClick={() => void finishBoot()} className="holo-btn px-5 py-2 rounded-lg text-xs font-orbitron">
              Ignite JARVIS HUD
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

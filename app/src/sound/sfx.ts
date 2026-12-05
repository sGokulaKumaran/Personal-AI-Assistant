// WebAudio synthesized sci-fi HUD chimes (no external audio assets required)

class HudSfx {
  private ctx: AudioContext | null = null;
  public enabled = true;

  private ensureCtx(): AudioContext | null {
    if (!this.enabled || typeof window === "undefined") return null;
    try {
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) this.ctx = new AudioCtx();
      }
      if (this.ctx && this.ctx.state === "suspended") {
        void this.ctx.resume();
      }
      return this.ctx;
    } catch {
      return null;
    }
  }

  private tone(freq: number, endFreq: number, dur: number, gainPeak = 0.06, type: OscillatorType = "sine"): void {
    const ctx = this.ensureCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    osc.frequency.exponentialRampToValueAtTime(endFreq, now + dur);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainPeak, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + dur + 0.02);
  }

  wake(): void {
    this.tone(520, 980, 0.14, 0.055, "sine");
    window.setTimeout(() => this.tone(780, 1240, 0.12, 0.04, "triangle"), 60);
  }

  panelOpen(): void {
    this.tone(360, 720, 0.11, 0.035, "sine");
  }

  confirm(): void {
    this.tone(660, 1320, 0.16, 0.05, "triangle");
  }

  alert(): void {
    this.tone(440, 320, 0.22, 0.07, "sawtooth");
  }
}

export const hudSfx = new HudSfx();

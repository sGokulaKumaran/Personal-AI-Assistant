import React, { useEffect, useRef, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { useJarvisStore } from "../state/store";
import { closeWindow } from "../lib/tauri";
import { sidecar } from "../lib/ws";
import { hudSfx } from "../sound/sfx";

export const GateWindow: React.FC = () => {
  const gateRequest = useJarvisStore((s) => s.gateRequest);
  const setGateRequest = useJarvisStore((s) => s.setGateRequest);

  const [armed, setArmed] = useState(false);
  const [remaining, setRemaining] = useState(30);
  const [armProgress, setArmProgress] = useState(0);
  const pointerDownInside = useRef(false);

  useEffect(() => {
    if (!gateRequest) return;
    hudSfx.alert();
    setArmed(false);
    setArmProgress(0);
    setRemaining(gateRequest.timeout_s || 30);

    const delay = gateRequest.arm_delay_ms || 500;
    const start = performance.now();

    const armIv = window.setInterval(() => {
      const pct = Math.min(100, ((performance.now() - start) / delay) * 100);
      setArmProgress(pct);
      if (pct >= 100) {
        setArmed(true);
        window.clearInterval(armIv);
      }
    }, 25);

    const ttlIv = window.setInterval(() => {
      setRemaining((r) => {
        if (r <= 1) {
          window.clearInterval(ttlIv);
          void respond(false);
          return 0;
        }
        return r - 1;
      });
    }, 1000);

    return () => {
      window.clearInterval(armIv);
      window.clearInterval(ttlIv);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gateRequest?.nonce]);

  const respond = async (approve: boolean) => {
    if (!gateRequest) return;
    try {
      await sidecar.call("gate_respond", {
        nonce: gateRequest.nonce,
        approve,
      });
    } finally {
      setGateRequest(null);
      void closeWindow("gate");
    }
  };

  // Capture and swallow Enter / Return / Space / Alt shortcuts at the window level
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        void respond(false);
        return;
      }
      if (
        e.key === "Enter" ||
        e.key === "NumpadEnter" ||
        e.key === " " ||
        e.code === "Space" ||
        e.altKey
      ) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gateRequest]);

  if (!gateRequest) {
    return (
      <div className="w-screen h-screen flex items-center justify-center threat-glass rounded-2xl p-6 text-sm font-mono-tech text-[#FF8899]">
        Awaiting security clearance payload...
      </div>
    );
  }

  const handlePointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (armed && e.isTrusted && e.pointerType === "mouse" && e.button === 0) {
      pointerDownInside.current = true;
    } else {
      pointerDownInside.current = false;
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    const validPress = pointerDownInside.current;
    pointerDownInside.current = false;
    if (validPress && armed && e.isTrusted && e.pointerType === "mouse" && e.button === 0) {
      hudSfx.confirm();
      void respond(true);
    }
  };

  return (
    <div
      data-testid="gate-window"
      className="w-screen h-screen threat-glass rounded-2xl p-6 flex flex-col justify-between"
    >
      <div className="flex items-center justify-between">
        <span className="px-2.5 py-1 rounded bg-[#FF2E4D]/20 border border-[#FF2E4D] text-[#FF8899] text-xs font-orbitron tracking-wider flex items-center gap-1.5">
          <ShieldAlert className="w-4 h-4 text-[#FF2E4D]" />
          SECURITY CLEARANCE // RISK {gateRequest.risk}
        </span>
        <span className="font-mono-tech text-xs text-[#E6FBFF]/70">
          Auto-deny in {remaining}s
        </span>
      </div>

      <div className="space-y-3 my-2">
        <h1 className="text-xl font-bold text-white">{gateRequest.title}</h1>
        <p className="text-xs text-[#E6FBFF]/80">{gateRequest.reason}</p>

        <div className="rounded-lg bg-[#1A0408] border border-[#FF2E4D] p-3">
          <div className="text-[10px] font-orbitron text-[#FF8899] tracking-widest mb-1">
            EXACT TARGET PATH:
          </div>
          <div
            data-testid="gate-target-path"
            className="font-mono-tech text-sm font-bold text-[#FF2E4D] break-all select-text"
          >
            {gateRequest.target}
          </div>
        </div>

        <p className="text-[11px] text-[#E6FBFF]/65">
          Keyboard approval (Enter / Space) is disabled. Click AUTHORIZE with a physical mouse
          after arming completes, or press Esc to abort.
        </p>
      </div>

      <div className="flex items-center justify-between gap-4">
        <button
          type="button"
          tabIndex={-1}
          onClick={() => void respond(false)}
          className="holo-btn px-4 py-2 rounded-lg text-xs font-orbitron"
        >
          ABORT (ESC)
        </button>

        <button
          type="button"
          tabIndex={-1}
          data-testid="gate-authorize-btn"
          disabled={!armed}
          onPointerDown={handlePointerDown}
          onPointerUp={handlePointerUp}
          onKeyDown={(e) => {
            e.preventDefault();
            e.stopPropagation();
          }}
          className={`relative overflow-hidden px-5 py-2.5 rounded-lg text-xs font-orbitron font-bold transition-all ${
            armed
              ? "bg-[#7F1D1D] border border-[#FF2E4D] text-white cursor-pointer hover:bg-[#991B1B]"
              : "bg-[#2A0A0E] border border-[#7F1D1D] text-[#9CA3AF] cursor-not-allowed"
          }`}
        >
          <span
            className="absolute left-0 bottom-0 h-0.5 bg-[#FF2E4D]"
            style={{ width: `${armProgress}%` }}
          />
          {armed ? "AUTHORIZE (MOUSE CLICK ONLY)" : `ARMING (${Math.round(armProgress)}%)...`}
        </button>
      </div>
    </div>
  );
};

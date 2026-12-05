"""Headless Background Audio Pipeline publishing real-time events to EventBus (no Qt)."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from enum import Enum
from typing import Any, Callable

import numpy as np
import sounddevice as sd

from john_wick.audio.stt import FasterWhisperSTT
from john_wick.audio.tts import VoiceEngine
from john_wick.audio.wake_word import VoskWakeWordSpotter
from john_wick.config import AppSettings, BackgroundMode
from john_wick.core.agent import JohnWickAgent, TurnExecutionResult

log = logging.getLogger("john_wick.pipeline")


class PipelineState(str, Enum):
    IDLE_SENTINEL = "idle_sentinel"
    STEALTH_MIC_CLOSED = "stealth_mic_closed"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    FOLLOWUP_WINDOW = "followup_window"
    LOCKDOWN = "lockdown"


class AudioPipeline:
    """Headless voice controller publishing structured events to EventBus."""

    def __init__(
        self,
        *,
        agent: JohnWickAgent,
        wake_spotter: VoskWakeWordSpotter,
        stt: FasterWhisperSTT,
        tts: VoiceEngine,
        settings_supplier: Callable[[], AppSettings],
        vault_supplier: Callable[[str], str | None],
        publish_event: Callable[[str, dict[str, Any]], None],
        wake_verifier_stt: FasterWhisperSTT | None = None,
        on_local_ui_action: Callable[[str], None] | None = None,
    ) -> None:
        self._agent = agent
        self._wake = wake_spotter
        self._stt = stt
        self._wake_verifier = wake_verifier_stt
        self._tts = tts
        self._get_settings = settings_supplier
        self._get_secret = vault_supplier
        self._publish = publish_event
        self._on_local_ui_action = on_local_ui_action

        self._stop_event = threading.Event()
        self._manual_trigger = threading.Event()
        self._cancel_listen = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = PipelineState.IDLE_SENTINEL
        self._pending_text_queue: list[str] = []
        self._queue_lock = threading.Lock()
        self._barge_in_requested = threading.Event()
        self._last_rms_emit: float = 0.0
        self._calibrating = threading.Event()

    @property
    def state(self) -> PipelineState:
        return self._state

    def _set_state(self, new_state: PipelineState) -> None:
        if new_state != self._state:
            self._state = new_state
            self._publish("state", {"state": new_state.value})

    def _emit_mic_rms(self, rms: float) -> None:
        now = time.monotonic()
        if rms == 0.0 or (now - self._last_rms_emit) >= 0.033:  # 30 Hz throttle
            self._last_rms_emit = now
            self._publish("mic_level", {"level": round(float(rms), 4)})

    def _emit_tts_rms(self, rms: float) -> None:
        now = time.monotonic()
        if rms == 0.0 or (now - self._last_rms_emit) >= 0.033:
            self._last_rms_emit = now
            self._publish("tts_level", {"level": round(float(rms), 4)})

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        settings = self._get_settings()
        loaded = self._wake.load(hair_trigger=settings.hair_trigger_mode)
        if not loaded and settings.background_mode == BackgroundMode.ALWAYS_ON_SENTINEL:
            self._publish(
                "health",
                {
                    "status": "warning",
                    "code": "vosk_missing",
                    "message": "Wake-word model not installed. Download it in Boot / Voice Lab.",
                    "action": "download_vosk",
                },
            )
        self._thread = threading.Thread(target=self._run_loop, name="JohnWickAudioLoop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cancel_listen.set()
        self._manual_trigger.set()
        self._tts.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def trigger_listen(self) -> None:
        if self._tts.is_speaking:
            self._barge_in_requested.set()
            self._tts.stop()
        self._manual_trigger.set()

    def cancel_active(self) -> None:
        self._cancel_listen.set()
        self._tts.stop()

    def submit_text_command(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        if self._tts.is_speaking:
            self._tts.stop()
        with self._queue_lock:
            self._pending_text_queue.append(clean)
        self._manual_trigger.set()

    def speak_alert(self, text: str) -> None:
        settings = self._get_settings()
        if settings.kill_switches.master_lockdown:
            return
        threading.Thread(
            target=self._tts.speak,
            kwargs={
                "text": text,
                "voice_id": settings.voice_id,
                "elevenlabs_key": self._get_secret("elevenlabs"),
                "tts_rms_cb": self._emit_tts_rms,
                "reply_start_cb": lambda d, t: self._publish("reply_start", {"duration_ms": d, "text": t}),
                "reply_word_cb": lambda w, i: self._publish("reply_word", {"word": w, "index": i}),
            },
            daemon=True,
        ).start()

    def refresh_settings(self) -> None:
        settings = self._get_settings()
        if settings.preferences.auto_sync_wake_word:
            self._wake.set_assistant_name(settings.preferences.assistant_name)
        self._wake.set_hair_trigger(settings.hair_trigger_mode)
        self._stt.set_model_size(settings.stt_model_size)
        if settings.kill_switches.master_lockdown:
            self._tts.stop()

    def run_mic_level_probe(self, duration_s: float = 2.0, device_index: int | None = None) -> dict[str, Any]:
        """Short mic test returning peak/avg RMS while streaming mic_level events."""
        peaks: list[float] = []

        def _cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            rms = float(np.sqrt(np.mean(np.square(indata[:, 0]))))
            norm = min(1.0, rms * 10.0)
            peaks.append(rms)
            self._emit_mic_rms(norm)

        try:
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=1024,
                device=device_index,
                callback=_cb,
            ):
                time.sleep(max(0.5, min(5.0, duration_s)))
        except Exception as exc:
            return {"ok": False, "error": str(exc), "peak": 0.0}
        finally:
            self._emit_mic_rms(0.0)

        avg = float(np.mean(peaks)) if peaks else 0.0
        mx = float(np.max(peaks)) if peaks else 0.0
        return {"ok": True, "avg_rms": round(avg, 5), "peak_rms": round(mx, 5)}

    def set_assistant_name(self, name: str) -> None:
        self._wake.set_assistant_name(name)

    def run_wake_calibration_step(
        self, timeout_s: float = 8.0, device_index: int | None = None
    ) -> dict[str, Any]:
        """Wait for one 'Hey Hermes' utterance during interactive calibration."""
        self._calibrating.set()
        self._wake.load(hair_trigger=True)
        self._wake.reset()
        ring: deque[np.ndarray] = deque(maxlen=16)  # ~1.6s at 100ms chunks
        matched: dict[str, Any] = {"ok": False, "phrase": "", "peak_rms": 0.0}

        def _cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            mono = indata[:, 0].copy()
            ring.append(mono)
            rms = float(np.sqrt(np.mean(np.square(mono))))
            matched["peak_rms"] = max(matched["peak_rms"], rms)
            self._emit_mic_rms(min(1.0, rms * 10.0))
            pcm = (np.clip(mono, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            hit = self._wake.process_pcm16(pcm)
            if hit:
                matched["ok"] = True
                matched["phrase"] = hit

        deadline = time.monotonic() + timeout_s
        try:
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=1600,
                device=device_index,
                callback=_cb,
            ):
                while time.monotonic() < deadline and not matched["ok"] and not self._stop_event.is_set():
                    time.sleep(0.05)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            self._emit_mic_rms(0.0)
            self._calibrating.clear()
            self._wake.set_hair_trigger(self._get_settings().hair_trigger_mode)

        return matched

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._calibrating.is_set():
                time.sleep(0.1)
                continue

            settings = self._get_settings()

            pending_text = None
            with self._queue_lock:
                if self._pending_text_queue:
                    pending_text = self._pending_text_queue.pop(0)

            if pending_text is not None:
                self._manual_trigger.clear()
                self._process_utterance(pending_text, is_followup=False, speak_reply=True)
                continue

            if settings.kill_switches.master_lockdown:
                self._set_state(PipelineState.LOCKDOWN)
                time.sleep(0.25)
                continue

            if (
                settings.background_mode == BackgroundMode.HOTKEY_STEALTH
                or not self._wake.is_available
            ):
                self._set_state(PipelineState.STEALTH_MIC_CLOSED)
                if self._manual_trigger.wait(timeout=0.3):
                    self._manual_trigger.clear()
                    with self._queue_lock:
                        if self._pending_text_queue:
                            pending_text = self._pending_text_queue.pop(0)
                    if pending_text:
                        self._process_utterance(pending_text, is_followup=False, speak_reply=True)
                    else:
                        self._capture_and_handle(is_followup=False)
                continue

            self._set_state(PipelineState.IDLE_SENTINEL)
            triggered_phrase = self._wait_for_wake_word_or_trigger(settings)
            if self._stop_event.is_set():
                break
            if triggered_phrase:
                self._publish("state", {"state": "wake_detected", "phrase": triggered_phrase})
                self._capture_and_handle(is_followup=False)

    def _wait_for_wake_word_or_trigger(self, settings: AppSettings) -> str | None:
        self._wake.reset()
        detected: dict[str, str | None] = {"phrase": None}
        ring: deque[np.ndarray] = deque(maxlen=13)  # ~1.6s ring buffer at 128ms blocks

        def _audio_cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            if detected["phrase"] or self._manual_trigger.is_set() or self._calibrating.is_set():
                return
            mono = indata[:, 0].copy()
            ring.append(mono)
            pcm = (np.clip(mono, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            match = self._wake.process_pcm16(pcm)
            if match:
                detected["phrase"] = match

        try:
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=2048,
                device=settings.mic_device_index,
                callback=_audio_cb,
            ):
                while not self._stop_event.is_set():
                    if self._calibrating.is_set():
                        return None
                    cur_settings = self._get_settings()
                    if (
                        cur_settings.kill_switches.master_lockdown
                        or cur_settings.background_mode != BackgroundMode.ALWAYS_ON_SENTINEL
                    ):
                        return None
                    if self._manual_trigger.is_set():
                        self._manual_trigger.clear()
                        with self._queue_lock:
                            if self._pending_text_queue:
                                return None
                        return "hotkey"
                    if detected["phrase"]:
                        # Stage-2 Whisper confirmation to cut false triggers
                        if self._wake_verifier is not None and ring:
                            buf = np.concatenate(list(ring))
                            ok, verified_text = self._wake.verify_wake_with_whisper(
                                buf,
                                self._wake_verifier,
                                hair_trigger=cur_settings.hair_trigger_mode,
                            )
                            if not ok:
                                log.debug("Rejected false wake '%s' (Whisper heard: '%s')", detected["phrase"], verified_text)
                                detected["phrase"] = None
                                ring.clear()
                                self._wake.reset()
                                continue
                        return detected["phrase"]
                    time.sleep(0.04)
        except Exception as exc:
            log.warning("Wake-word audio input stream unavailable: %s", exc)
            self._publish("health", {"status": "error", "code": "mic_unavailable", "message": str(exc)})
            time.sleep(0.5)
        return None

    def _capture_and_handle(self, *, is_followup: bool) -> None:
        settings = self._get_settings()
        self._cancel_listen.clear()
        self._set_state(PipelineState.LISTENING)
        self._wake.reset()

        block_frames = 1600  # 100 ms
        chunks: list[np.ndarray] = []
        speech_detected = False
        last_speech_ts = time.monotonic()
        start_ts = last_speech_ts
        noise_floor = max(0.008, settings.noise_floor)
        last_partial = ""

        def _cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            nonlocal speech_detected, last_speech_ts, last_partial
            mono = indata[:, 0].copy()
            chunks.append(mono)
            rms = float(np.sqrt(np.mean(np.square(mono)))) if len(mono) else 0.0
            self._emit_mic_rms(min(1.0, rms * 10.0))
            if rms > noise_floor:
                speech_detected = True
                last_speech_ts = time.monotonic()
            pcm = (np.clip(mono, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            partial = self._wake.process_partial_pcm16(pcm)
            if partial and partial != last_partial:
                last_partial = partial
                self._publish("partial_transcript", {"text": partial})

        try:
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=block_frames,
                device=settings.mic_device_index,
                callback=_cb,
            ):
                while True:
                    if self._cancel_listen.is_set() or self._stop_event.is_set():
                        return
                    now = time.monotonic()
                    if now - start_ts >= 10.0:
                        break
                    if speech_detected and (now - last_speech_ts) >= 1.15:
                        break
                    if not speech_detected and (now - start_ts) >= 4.0:
                        break
                    time.sleep(0.03)
        except Exception as exc:
            log.warning("Mic capture error: %s", exc)
            self._publish("health", {"status": "error", "code": "mic_capture_failed", "message": str(exc)})
            return
        finally:
            self._emit_mic_rms(0.0)

        if not chunks or not speech_detected:
            return

        transcript = self._stt.transcribe_audio_array(np.concatenate(chunks))
        if not transcript:
            return
        self._publish("final_transcript", {"text": transcript})
        self._process_utterance(transcript, is_followup=is_followup, speak_reply=True)

    def _process_utterance(
        self, text: str, *, is_followup: bool, speak_reply: bool
    ) -> None:
        # Local HUD control voice commands intercepted before LLM routing
        lower = re.sub(r"[^\w\s]", "", text.lower()).strip()
        name_lower = re.sub(r"[^\w\s]", "", (self._get_settings().preferences.assistant_name or "hermes").lower()).strip() or "hermes"
        if lower in (f"{name_lower} shut down", "shut down", f"{name_lower} quit", f"exit {name_lower}", "hermes shut down", "hermes quit", "exit hermes"):
            self._publish("turn_result", {"spoken_reply": "Powering down. Goodbye, sir.", "ui_card": "minimal_speech", "orb_animation": "gold_pulse_calm", "display_markdown": "", "quick_actions": [], "tier": "reflex", "provider": "local", "model": "sentinel", "latency_ms": 0, "gate_decision": "no_tool", "outcome": "shutdown", "card_payload": {}})
            if self._on_local_ui_action:
                self._on_local_ui_action("shutdown")
            return
        if lower in ("collapse", "minimize", "hide hud"):
            if self._on_local_ui_action:
                self._on_local_ui_action("collapse")
            return
        if lower in ("full hud", "full screen hud", "expand hud"):
            if self._on_local_ui_action:
                self._on_local_ui_action("fullhud")
            return

        self._set_state(PipelineState.THINKING)
        try:
            result: TurnExecutionResult = self._agent.handle_utterance(
                text, is_followup=is_followup
            )
            self._publish(
                "turn_result",
                {
                    "spoken_reply": result.spoken_reply,
                    "ui_card": result.ui_card.value,
                    "orb_animation": result.orb_animation.value,
                    "display_markdown": result.display_markdown,
                    "quick_actions": result.quick_actions,
                    "tier": result.tier.value,
                    "provider": result.provider,
                    "model": result.model,
                    "latency_ms": result.latency_ms,
                    "gate_decision": result.gate_decision,
                    "outcome": result.outcome,
                    "card_payload": self._serialize_payload(result.card_payload),
                },
            )
        except Exception as exc:
            log.exception("Agent turn processing failed: %s", exc)
            self._publish("error", {"message": str(exc)})
            return

        settings = self._get_settings()
        if speak_reply and result.spoken_reply:
            self._set_state(PipelineState.SPEAKING)
            self._barge_in_requested.clear()
            self._tts.speak(
                result.spoken_reply,
                voice_id=settings.voice_id,
                elevenlabs_key=self._get_secret("elevenlabs"),
                tts_rms_cb=self._emit_tts_rms,
                reply_start_cb=lambda d, t: self._publish("reply_start", {"duration_ms": d, "text": t}),
                reply_word_cb=lambda w, i: self._publish("reply_word", {"word": w, "index": i}),
                health_cb=lambda c, m: self._publish("health", {"status": "warning", "code": c, "message": m}),
            )

        if settings.followup_window_seconds > 0 and not self._stop_event.is_set():
            if self._barge_in_requested.is_set():
                self._barge_in_requested.clear()
                self._capture_and_handle(is_followup=True)
                return

            self._set_state(PipelineState.FOLLOWUP_WINDOW)
            self._wait_followup_window(settings)

    @staticmethod
    def _serialize_payload(payload: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in payload.items():
            if hasattr(v, "due_at_utc") and hasattr(v, "id"):
                out[k] = {
                    "id": v.id,
                    "message": v.message,
                    "due_at_utc": v.due_at_utc.isoformat(),
                    "recurrence": v.recurrence,
                    "status": v.status,
                    "mode": v.mode,
                    "metadata": v.metadata,
                    "is_overdue": v.is_overdue,
                }
            else:
                out[k] = v
        return out

    def _wait_followup_window(self, settings: AppSettings) -> None:
        deadline = time.monotonic() + settings.followup_window_seconds
        speech_detected = False
        noise_floor = max(0.015, settings.noise_floor * 1.5)

        def _followup_cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            nonlocal speech_detected
            rms = float(np.sqrt(np.mean(np.square(indata[:, 0]))))
            self._emit_mic_rms(min(1.0, rms * 10.0))
            if rms > noise_floor:
                speech_detected = True

        try:
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=1024,
                device=settings.mic_device_index,
                callback=_followup_cb,
            ):
                while time.monotonic() < deadline and not self._stop_event.is_set():
                    with self._queue_lock:
                        if self._pending_text_queue:
                            return
                    if self._manual_trigger.is_set():
                        self._manual_trigger.clear()
                        speech_detected = True
                        break
                    if speech_detected:
                        break
                    time.sleep(0.05)
        except Exception:
            time.sleep(min(1.0, settings.followup_window_seconds))
            return
        finally:
            self._emit_mic_rms(0.0)

        if speech_detected and not self._stop_event.is_set():
            self._capture_and_handle(is_followup=True)

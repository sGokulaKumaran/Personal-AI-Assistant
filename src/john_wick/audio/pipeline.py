"""Background Audio Pipeline coordinating Wake Word, Hotkey, STT, 6s Follow-Up, and TTS."""

from __future__ import annotations

import logging
import threading
import time
from enum import Enum
from typing import Callable

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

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


class AudioPipeline(QObject):
    """Background voice controller emitting Qt signals to the Overlay UI."""

    state_changed = Signal(str)  # PipelineState.value
    mic_rms_updated = Signal(float)
    tts_rms_updated = Signal(float)
    wake_detected = Signal(str)
    transcript_ready = Signal(str)
    turn_completed = Signal(object)  # TurnExecutionResult
    error_occurred = Signal(str)

    def __init__(
        self,
        *,
        agent: JohnWickAgent,
        wake_spotter: VoskWakeWordSpotter,
        stt: FasterWhisperSTT,
        tts: VoiceEngine,
        settings_supplier: Callable[[], AppSettings],
        vault_supplier: Callable[[str], str | None],
    ) -> None:
        super().__init__()
        self._agent = agent
        self._wake = wake_spotter
        self._stt = stt
        self._tts = tts
        self._get_settings = settings_supplier
        self._get_secret = vault_supplier

        self._stop_event = threading.Event()
        self._manual_trigger = threading.Event()
        self._cancel_listen = threading.Event()
        self._thread: threading.Thread | None = None
        self._hotkey_listener = None
        self._state = PipelineState.IDLE_SENTINEL
        self._pending_text_queue: list[str] = []
        self._queue_lock = threading.Lock()
        self._barge_in_requested = threading.Event()

    @property
    def state(self) -> PipelineState:
        return self._state

    def _set_state(self, new_state: PipelineState) -> None:
        if new_state != self._state:
            self._state = new_state
            self.state_changed.emit(new_state.value)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        settings = self._get_settings()
        self._wake.load(hair_trigger=settings.hair_trigger_mode)
        self._start_global_hotkey(settings.hotkey)
        self._thread = threading.Thread(target=self._run_loop, name="JohnWickAudioLoop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cancel_listen.set()
        self._tts.stop()
        self._stop_global_hotkey()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)

    def trigger_listen(self) -> None:
        """Summon John Wick via hotkey, tray click, or orb button (supports barge-in)."""
        if self._tts.is_speaking:
            self._barge_in_requested.set()
            self._tts.stop()
        self._manual_trigger.set()

    def submit_text_command(self, text: str) -> None:
        """Execute a typed silent directive through the exact same agentic & UI pipeline."""
        clean = (text or "").strip()
        if not clean:
            return
        if self._tts.is_speaking:
            self._tts.stop()
        with self._queue_lock:
            self._pending_text_queue.append(clean)
        self._manual_trigger.set()

    def speak_alert(self, text: str) -> None:
        """Speak an autonomous reminder alert on a background worker."""
        settings = self._get_settings()
        if settings.kill_switches.master_lockdown:
            return
        threading.Thread(
            target=self._tts.speak,
            kwargs={
                "text": text,
                "voice_id": settings.voice_id,
                "elevenlabs_key": self._get_secret("elevenlabs"),
                "tts_rms_cb": self.tts_rms_updated.emit,
            },
            daemon=True,
        ).start()

    def refresh_settings(self) -> None:
        settings = self._get_settings()
        self._wake.set_hair_trigger(settings.hair_trigger_mode)
        self._stt.set_model_size(settings.stt_model_size)
        if settings.kill_switches.master_lockdown:
            self._tts.stop()

    def _start_global_hotkey(self, hotkey_combo: str) -> None:
        self._stop_global_hotkey()
        try:
            from pynput import keyboard

            self._hotkey_listener = keyboard.GlobalHotKeys({hotkey_combo: self.trigger_listen})
            self._hotkey_listener.start()
        except Exception as exc:
            log.warning("Could not register global hotkey '%s': %s", hotkey_combo, exc)

    def _stop_global_hotkey(self) -> None:
        if self._hotkey_listener is not None:
            try:
                self._hotkey_listener.stop()
            except Exception:
                pass
            self._hotkey_listener = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            settings = self._get_settings()

            # Check pending silent text commands first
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

            # If Stealth mode OR Vosk not yet installed -> mic completely closed until manual trigger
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

            # Always-On Sentinel mode: stream 16 kHz audio purely to local CPU Vosk spotter
            self._set_state(PipelineState.IDLE_SENTINEL)
            triggered_phrase = self._wait_for_wake_word_or_trigger(settings)
            if self._stop_event.is_set():
                break
            if triggered_phrase:
                self.wake_detected.emit(triggered_phrase)
                self._capture_and_handle(is_followup=False)

    def _wait_for_wake_word_or_trigger(self, settings: AppSettings) -> str | None:
        self._wake.reset()
        detected: dict[str, str | None] = {"phrase": None}

        def _audio_cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            if detected["phrase"] or self._manual_trigger.is_set():
                return
            pcm = (np.clip(indata[:, 0], -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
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
                        return detected["phrase"]
                    time.sleep(0.04)
        except Exception as exc:
            log.warning("Wake-word audio input stream unavailable: %s", exc)
            time.sleep(0.5)
        return None

    def _capture_and_handle(self, *, is_followup: bool) -> None:
        settings = self._get_settings()
        self._cancel_listen.clear()
        self._set_state(PipelineState.LISTENING)
        transcript = self._stt.record_and_transcribe(
            device_index=settings.mic_device_index,
            rms_callback=self.mic_rms_updated.emit,
            cancel_event=self._cancel_listen,
        )
        if not transcript:
            return
        self.transcript_ready.emit(transcript)
        self._process_utterance(transcript, is_followup=is_followup, speak_reply=True)

    def _process_utterance(
        self, text: str, *, is_followup: bool, speak_reply: bool
    ) -> None:
        self._set_state(PipelineState.THINKING)
        try:
            result: TurnExecutionResult = self._agent.handle_utterance(
                text, is_followup=is_followup
            )
            self.turn_completed.emit(result)
        except Exception as exc:
            log.exception("Agent turn processing failed: %s", exc)
            self.error_occurred.emit(str(exc))
            return

        settings = self._get_settings()
        if speak_reply and result.spoken_reply:
            self._set_state(PipelineState.SPEAKING)
            self._barge_in_requested.clear()
            self._tts.speak(
                result.spoken_reply,
                voice_id=settings.voice_id,
                elevenlabs_key=self._get_secret("elevenlabs"),
                tts_rms_cb=self.tts_rms_updated.emit,
            )

        # 6-second Follow-Up Window (if enabled and not interrupted by text queue)
        if settings.followup_window_seconds > 0 and not self._stop_event.is_set():
            if self._barge_in_requested.is_set():
                self._barge_in_requested.clear()
                self._capture_and_handle(is_followup=True)
                return

            self._set_state(PipelineState.FOLLOWUP_WINDOW)
            self._wait_followup_window(settings)

    def _wait_followup_window(self, settings: AppSettings) -> None:
        deadline = time.monotonic() + settings.followup_window_seconds
        speech_detected = False

        def _followup_cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            nonlocal speech_detected
            rms = float(np.sqrt(np.mean(np.square(indata[:, 0]))))
            self.mic_rms_updated.emit(min(1.0, rms * 10.0))
            if rms > 0.022:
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
            self.mic_rms_updated.emit(0.0)

        if speech_detected and not self._stop_event.is_set():
            self._capture_and_handle(is_followup=True)

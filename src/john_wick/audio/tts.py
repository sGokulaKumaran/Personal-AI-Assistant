"""Multi-voice Speech Synthesis with word-sync events, Piper Neural, ElevenLabs, and SAPI fallback."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import httpx
import numpy as np
import sounddevice as sd

from john_wick.audio.model_manager import CURATED_VOICES, ModelManager, VoiceProfile

log = logging.getLogger("john_wick.tts")


class VoiceEngine:
    """Thread-safe multi-voice TTS engine emitting word-sync events and barge-in cancellation."""

    def __init__(self, model_manager: ModelManager) -> None:
        self._models = model_manager
        self._stop_event = threading.Event()
        self._speak_lock = threading.Lock()
        self._is_speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def stop(self) -> None:
        self._stop_event.set()

    def synthesize_to_pcm(
        self,
        text: str,
        *,
        voice_id: str = "jarvis_butler",
        elevenlabs_key: str | None = None,
    ) -> tuple[np.ndarray, int]:
        """Render speech to int16 PCM array and sample rate (used for playback and @voice tests)."""
        profile = CURATED_VOICES.get(voice_id, CURATED_VOICES["jarvis_butler"])

        if elevenlabs_key:
            res = self._render_elevenlabs(text, profile, elevenlabs_key)
            if res is not None:
                return res

        onnx_path = self._models.voice_onnx_path(profile.voice_id)
        if self._models.is_piper_engine_ready() and onnx_path is not None:
            res = self._render_piper(text, onnx_path)
            if res is not None:
                return res

        return self._render_sapi_pcm(text, profile)

    def speak(
        self,
        text: str,
        *,
        voice_id: str = "jarvis_butler",
        elevenlabs_key: str | None = None,
        tts_rms_cb: Callable[[float], None] | None = None,
        reply_start_cb: Callable[[int, str], None] | None = None,
        reply_word_cb: Callable[[str, int], None] | None = None,
        health_cb: Callable[[str, str], None] | None = None,
    ) -> None:
        clean = (text or "").strip()
        if not clean:
            return

        with self._speak_lock:
            self._stop_event.clear()
            self._is_speaking = True
            profile = CURATED_VOICES.get(voice_id, CURATED_VOICES["jarvis_butler"])
            try:
                if not elevenlabs_key and not self._models.is_voice_neural_ready(profile.voice_id):
                    if health_cb:
                        health_cb(
                            "voice_missing",
                            f"Neural voice '{profile.display_name}' not installed; using SAPI fallback.",
                        )

                samples, sample_rate = self.synthesize_to_pcm(
                    clean, voice_id=voice_id, elevenlabs_key=elevenlabs_key
                )
                duration_ms = int((len(samples) / max(1, sample_rate)) * 1000)
                if reply_start_cb:
                    reply_start_cb(duration_ms, clean)

                word_thread = None
                if reply_word_cb and duration_ms > 0:
                    word_thread = threading.Thread(
                        target=self._emit_timed_words,
                        args=(clean, duration_ms, reply_word_cb),
                        daemon=True,
                    )
                    word_thread.start()

                self._stream_pcm16(samples, sample_rate, tts_rms_cb)
                if word_thread is not None:
                    word_thread.join(timeout=0.3)
            finally:
                self._is_speaking = False
                if tts_rms_cb is not None:
                    tts_rms_cb(0.0)

    def _emit_timed_words(
        self,
        text: str,
        duration_ms: int,
        reply_word_cb: Callable[[str, int], None],
    ) -> None:
        words = text.split()
        if not words:
            return
        total_chars = max(1, sum(len(w) for w in words))
        elapsed = 0.0
        total_s = max(0.2, duration_ms / 1000.0) * 0.92
        for idx, word in enumerate(words):
            if self._stop_event.is_set():
                break
            reply_word_cb(word, idx)
            step = total_s * (len(word) / total_chars)
            time.sleep(min(0.45, max(0.05, step)))
            elapsed += step

    def _stream_pcm16(
        self,
        samples: np.ndarray,
        sample_rate: int,
        tts_rms_cb: Callable[[float], None] | None,
    ) -> None:
        if samples.size == 0:
            return
        block = max(256, int(sample_rate / 30))  # ~30 Hz
        try:
            with sd.OutputStream(samplerate=sample_rate, channels=1, dtype="int16") as stream:
                for idx in range(0, len(samples), block):
                    if self._stop_event.is_set():
                        break
                    chunk = samples[idx : idx + block]
                    if tts_rms_cb is not None and chunk.size:
                        rms = float(np.sqrt(np.mean(np.square(chunk.astype(np.float32) / 32768.0))))
                        tts_rms_cb(min(1.0, rms * 4.5))
                    stream.write(chunk.reshape(-1, 1))
        except Exception as exc:
            log.warning("Audio output stream failed: %s", exc)

    def _render_piper(self, text: str, onnx_path: Path) -> tuple[np.ndarray, int] | None:
        try:
            cfg_path = Path(str(onnx_path) + ".json")
            sample_rate = 22050
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                sample_rate = int(cfg.get("audio", {}).get("sample_rate", 22050))

            proc = subprocess.Popen(
                [str(self._models.piper_exe), "--model", str(onnx_path), "--output-raw"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
            pcm_bytes, stderr_bytes = proc.communicate(input=text.encode("utf-8"), timeout=25)
            if proc.returncode != 0 or not pcm_bytes:
                log.warning(
                    "Piper exited %s: %s",
                    proc.returncode,
                    stderr_bytes.decode(errors="ignore"),
                )
                return None
            return np.frombuffer(pcm_bytes, dtype=np.int16).copy(), sample_rate
        except Exception as exc:
            log.warning("Piper synthesis error: %s", exc)
            return None

    @staticmethod
    def _render_elevenlabs(
        text: str, profile: VoiceProfile, api_key: str
    ) -> tuple[np.ndarray, int] | None:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{profile.elevenlabs_voice_id}?output_format=pcm_22050"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    url,
                    headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                    json={"text": text, "model_id": "eleven_turbo_v2_5"},
                )
                resp.raise_for_status()
                return np.frombuffer(resp.content, dtype=np.int16).copy(), 22050
        except Exception as exc:
            log.warning("ElevenLabs synthesis failed: %s", exc)
            return None

    @staticmethod
    def _render_sapi_pcm(text: str, profile: VoiceProfile) -> tuple[np.ndarray, int]:
        tmp_wav: Path | None = None
        try:
            import pyttsx3

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_wav = Path(tf.name)

            engine = pyttsx3.init()
            voices = engine.getProperty("voices") or []
            chosen_id = None
            for hint in profile.sapi_hints:
                for v in voices:
                    v_name = f"{getattr(v, 'name', '')} {getattr(v, 'id', '')}".lower()
                    if hint in v_name:
                        chosen_id = v.id
                        break
                if chosen_id:
                    break
            if chosen_id:
                engine.setProperty("voice", chosen_id)
            engine.setProperty("rate", 178)
            engine.save_to_file(text, str(tmp_wav))
            engine.runAndWait()
            engine.stop()

            if tmp_wav.exists() and tmp_wav.stat().st_size > 44:
                with wave.open(str(tmp_wav), "rb") as wf:
                    sr = wf.getframerate()
                    channels = wf.getnchannels()
                    frames = wf.readframes(wf.getnframes())
                arr = np.frombuffer(frames, dtype=np.int16).copy()
                if channels > 1:
                    arr = arr.reshape(-1, channels)[:, 0]
                return arr, sr
        except Exception as exc:
            log.warning("Windows SAPI synthesis failed: %s", exc)
        finally:
            if tmp_wav and tmp_wav.exists():
                try:
                    tmp_wav.unlink()
                except OSError:
                    pass
        return np.zeros(0, dtype=np.int16), 22050

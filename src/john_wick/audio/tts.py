"""Multi-voice Speech Synthesis (Piper Neural Male/Female + Windows SAPI WAV-stream + ElevenLabs).

Synthesizes audio into PCM/WAV buffers and streams via sounddevice so BOTH neural
Piper and instant SAPI fallback drive real-time 60Hz `tts_rms` orb animation and
support immediate mid-sentence barge-in stopping.
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Callable

import httpx
import numpy as np
import sounddevice as sd

from john_wick.audio.model_manager import CURATED_VOICES, ModelManager, VoiceProfile

log = logging.getLogger("john_wick.tts")


class VoiceEngine:
    """Thread-safe multi-voice TTS engine with barge-in cancellation."""

    def __init__(self, model_manager: ModelManager) -> None:
        self._models = model_manager
        self._stop_event = threading.Event()
        self._speak_lock = threading.Lock()
        self._is_speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def stop(self) -> None:
        """Immediately halt active speech playback (for barge-in or Excommunicado Lockdown)."""
        self._stop_event.set()

    def speak(
        self,
        text: str,
        *,
        voice_id: str = "john_male",
        elevenlabs_key: str | None = None,
        tts_rms_cb: Callable[[float], None] | None = None,
    ) -> None:
        clean = (text or "").strip()
        if not clean:
            return

        with self._speak_lock:
            self._stop_event.clear()
            self._is_speaking = True
            profile = CURATED_VOICES.get(voice_id, CURATED_VOICES["john_male"])
            try:
                if elevenlabs_key:
                    if self._speak_elevenlabs(clean, profile, elevenlabs_key, tts_rms_cb):
                        return

                onnx_path = self._models.voice_onnx_path(profile.voice_id)
                if self._models.is_piper_engine_ready() and onnx_path is not None:
                    if self._speak_piper(clean, onnx_path, tts_rms_cb):
                        return

                self._speak_sapi_buffered(clean, profile, tts_rms_cb)
            finally:
                self._is_speaking = False
                if tts_rms_cb is not None:
                    tts_rms_cb(0.0)

    def _stream_pcm16(
        self,
        samples: np.ndarray,
        sample_rate: int,
        tts_rms_cb: Callable[[float], None] | None,
    ) -> None:
        if samples.size == 0:
            return
        block = max(256, int(sample_rate / 40))  # ~25ms chunks (~40 Hz)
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

    def _speak_piper(
        self,
        text: str,
        onnx_path: Path,
        tts_rms_cb: Callable[[float], None] | None,
    ) -> bool:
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
                log.warning("Piper exited with code %s: %s", proc.returncode, stderr_bytes.decode(errors="ignore"))
                return False
            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            self._stream_pcm16(samples, sample_rate, tts_rms_cb)
            return True
        except Exception as exc:
            log.warning("Piper TTS fallback triggered: %s", exc)
            return False

    def _speak_elevenlabs(
        self,
        text: str,
        profile: VoiceProfile,
        api_key: str,
        tts_rms_cb: Callable[[float], None] | None,
    ) -> bool:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{profile.elevenlabs_voice_id}?output_format=pcm_22050"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    url,
                    headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                    json={"text": text, "model_id": "eleven_turbo_v2_5"},
                )
                resp.raise_for_status()
                samples = np.frombuffer(resp.content, dtype=np.int16)
                self._stream_pcm16(samples, 22050, tts_rms_cb)
                return True
        except Exception as exc:
            log.warning("ElevenLabs TTS failed, falling back locally: %s", exc)
            return False

    def _speak_sapi_buffered(
        self,
        text: str,
        profile: VoiceProfile,
        tts_rms_cb: Callable[[float], None] | None,
    ) -> None:
        """Synthesize via Windows SAPI into temp WAV and stream PCM so orb sync & barge-in work."""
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
                arr = np.frombuffer(frames, dtype=np.int16)
                if channels > 1:
                    arr = arr.reshape(-1, channels)[:, 0]
                self._stream_pcm16(arr, sr, tts_rms_cb)
        except Exception as exc:
            log.warning("Windows SAPI TTS failed: %s", exc)
        finally:
            if tmp_wav and tmp_wav.exists():
                try:
                    tmp_wav.unlink()
                except OSError:
                    pass

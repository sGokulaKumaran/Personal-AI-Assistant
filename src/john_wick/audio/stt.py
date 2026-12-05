"""On-demand CPU int8 Faster-Whisper Speech-to-Text with live RMS metering."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

log = logging.getLogger("john_wick.stt")


class FasterWhisperSTT:
    """Lazy-loaded CPU int8 Whisper recognizer that keeps idle VRAM at 0 MB."""

    def __init__(self, whisper_cache_dir: Path, model_size: str = "base.en") -> None:
        self.whisper_cache_dir = whisper_cache_dir
        self.model_size = model_size
        self._model = None
        self._lock = threading.Lock()

    def set_model_size(self, model_size: str) -> None:
        if model_size != self.model_size:
            with self._lock:
                self.model_size = model_size
                self._model = None

    def _ensure_model(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self.whisper_cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = WhisperModel(
                    self.model_size,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(self.whisper_cache_dir),
                )
            return self._model

    def record_and_transcribe(
        self,
        *,
        sample_rate: int = 16000,
        device_index: int | None = None,
        max_seconds: float = 10.0,
        silence_duration_s: float = 1.15,
        rms_callback: Callable[[float], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Capture utterance until end-of-speech silence and transcribe on CPU."""
        block_frames = int(sample_rate * 0.05)  # 50 ms blocks (20 Hz+)
        chunks: list[np.ndarray] = []
        speech_detected = False
        last_speech_ts = time.monotonic()
        start_ts = last_speech_ts
        noise_floor = 0.012

        def _callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            nonlocal speech_detected, last_speech_ts
            mono = indata[:, 0].copy()
            chunks.append(mono)
            rms = float(np.sqrt(np.mean(np.square(mono)))) if len(mono) else 0.0
            norm_rms = min(1.0, rms * 10.0)
            if rms_callback is not None:
                rms_callback(norm_rms)
            if rms > noise_floor:
                speech_detected = True
                last_speech_ts = time.monotonic()

        try:
            with sd.InputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                blocksize=block_frames,
                device=device_index,
                callback=_callback,
            ):
                while True:
                    if cancel_event and cancel_event.is_set():
                        return ""
                    now = time.monotonic()
                    if now - start_ts >= max_seconds:
                        break
                    if speech_detected and (now - last_speech_ts) >= silence_duration_s:
                        break
                    if not speech_detected and (now - start_ts) >= 4.0:
                        break
                    time.sleep(0.03)
        except Exception as exc:
            log.warning("Microphone capture failed during STT: %s", exc)
            return ""
        finally:
            if rms_callback is not None:
                rms_callback(0.0)

        if not chunks or not speech_detected:
            return ""

        audio = np.concatenate(chunks)
        return self.transcribe_audio_array(audio)

    def transcribe_audio_array(self, audio_float32: np.ndarray) -> str:
        if audio_float32.size < 800:
            return ""
        model = self._ensure_model()
        segments, _info = model.transcribe(
            audio_float32,
            language="en",
            beam_size=1,
            vad_filter=True,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        return text

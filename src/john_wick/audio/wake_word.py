"""Lightweight CPU-only constrained-grammar Wake-Word Spotter for 'Hey John' / 'Hey Wick'."""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("john_wick.wake_word")

STANDARD_WAKE_PHRASES = ("hey john", "hey wick", "john wick")
HAIR_TRIGGER_PHRASES = ("hey john", "hey wick", "john wick", "john", "wick")


class VoskWakeWordSpotter:
    """Offline CPU keyword spotter using constrained Vosk grammar."""

    def __init__(self, model_dir: Path, sample_rate: int = 16000) -> None:
        self.model_dir = model_dir
        self.sample_rate = sample_rate
        self._model = None
        self._recognizer = None
        self._hair_trigger = False

    @property
    def is_available(self) -> bool:
        return self.model_dir.exists() and (self.model_dir / "am").exists()

    def load(self, *, hair_trigger: bool = False) -> bool:
        if not self.is_available:
            log.info("Vosk model not installed at %s; wake-word standby awaiting download.", self.model_dir)
            return False
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
            if self._model is None:
                self._model = Model(str(self.model_dir))
            self._hair_trigger = hair_trigger
            grammar = list(HAIR_TRIGGER_PHRASES if hair_trigger else STANDARD_WAKE_PHRASES) + ["[unk]"]
            self._recognizer = KaldiRecognizer(self._model, self.sample_rate, json.dumps(grammar))
            return True
        except Exception as exc:
            log.warning("Failed initializing Vosk wake-word spotter: %s", exc)
            self._recognizer = None
            return False

    def set_hair_trigger(self, enabled: bool) -> None:
        if enabled != self._hair_trigger or self._recognizer is None:
            self.load(hair_trigger=enabled)

    def reset(self) -> None:
        if self._recognizer is not None:
            try:
                self._recognizer.Reset()
            except Exception:
                pass

    def process_pcm16(self, pcm_bytes: bytes) -> str | None:
        """Feed 16 kHz int16 mono PCM bytes. Returns matched wake phrase or None."""
        if self._recognizer is None:
            return None
        try:
            if self._recognizer.AcceptWaveform(pcm_bytes):
                res = json.loads(self._recognizer.Result())
                text = str(res.get("text", "")).strip().lower()
            else:
                res = json.loads(self._recognizer.PartialResult())
                text = str(res.get("partial", "")).strip().lower()

            if not text:
                return None
            allowed = HAIR_TRIGGER_PHRASES if self._hair_trigger else STANDARD_WAKE_PHRASES
            for phrase in allowed:
                if text == phrase or phrase in text.split("[unk]")[0].strip():
                    self._recognizer.Reset()
                    return phrase
        except Exception:
            return None
        return None

"""Two-stage CPU Wake-Word Spotter (Vosk grammar + Whisper tiny.en confirmation) & Live Partial Streamer."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import numpy as np

log = logging.getLogger("john_wick.wake_word")

STANDARD_WAKE_PHRASES = ("hey hermes",)
HAIR_TRIGGER_PHRASES = ("hey hermes", "hermes")


def _build_wake_phrases(assistant_name: str, *, hair_trigger: bool = False) -> tuple[str, ...]:
    clean = re.sub(r"[^a-z0-9\s]", "", (assistant_name or "hermes").lower()).strip() or "hermes"
    if clean == "hermes":
        return HAIR_TRIGGER_PHRASES if hair_trigger else STANDARD_WAKE_PHRASES
    phrases = [f"hey {clean}"]
    if hair_trigger:
        phrases.append(clean)
    return tuple(phrases)


def matches_wake_phrase(
    transcript: str,
    *,
    hair_trigger: bool = False,
    assistant_name: str = "Hermes",
) -> str | None:
    """Fuzzy-match a Whisper-verified transcript against allowed wake phrases."""
    clean = re.sub(r"[^\w\s]", " ", (transcript or "").lower())
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return None
    name_clean = re.sub(r"[^a-z0-9\s]", "", (assistant_name or "hermes").lower()).strip() or "hermes"
    if name_clean == "hermes":
        pattern = (
            r"\b(hey\s+hermes|hey\s+hermis|hey\s+hermes|hermes|hermis)\b"
            if hair_trigger
            else r"\b(hey\s+hermes|hey\s+hermis)\b"
        )
        m = re.search(pattern, clean, re.IGNORECASE)
        if not m:
            return None
        matched = m.group(1)
        return "hey hermes" if "hey" in matched or not hair_trigger else "hermes"

    escaped = re.escape(name_clean)
    pattern = rf"\b(hey\s+{escaped}|{escaped})\b" if hair_trigger else rf"\b(hey\s+{escaped})\b"
    m = re.search(pattern, clean, re.IGNORECASE)
    if not m:
        return None
    matched = m.group(1)
    return f"hey {name_clean}" if "hey" in matched or not hair_trigger else name_clean


class VoskWakeWordSpotter:
    """Offline CPU keyword spotter using constrained Vosk grammar + optional free-form partial recognizer."""

    def __init__(self, model_dir: Path, sample_rate: int = 16000) -> None:
        self.model_dir = model_dir
        self.sample_rate = sample_rate
        self._model = None
        self._recognizer = None
        self._partial_recognizer = None
        self._hair_trigger = False
        self._assistant_name = "Hermes"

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
            distractors = ["hello", "hello there", "how is the weather", "what time is it", "good morning", "[unk]"]
            grammar = list(_build_wake_phrases(self._assistant_name, hair_trigger=hair_trigger)) + distractors
            self._recognizer = KaldiRecognizer(self._model, self.sample_rate, json.dumps(grammar))
            self._partial_recognizer = KaldiRecognizer(self._model, self.sample_rate)
            return True
        except Exception as exc:
            log.warning("Failed initializing Vosk wake-word spotter: %s", exc)
            self._recognizer = None
            self._partial_recognizer = None
            return False

    def set_hair_trigger(self, enabled: bool) -> None:
        if enabled != self._hair_trigger or self._recognizer is None:
            self.load(hair_trigger=enabled)

    def set_assistant_name(self, name: str) -> None:
        clean = (name or "Hermes").strip() or "Hermes"
        if clean != self._assistant_name:
            self._assistant_name = clean
            if self._recognizer is not None:
                self.load(hair_trigger=self._hair_trigger)

    def reset(self) -> None:
        for rec in (self._recognizer, self._partial_recognizer):
            if rec is not None:
                try:
                    rec.Reset()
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
            allowed = _build_wake_phrases(self._assistant_name, hair_trigger=self._hair_trigger)
            for phrase in allowed:
                if text == phrase or phrase in text.split("[unk]")[0].strip():
                    self._recognizer.Reset()
                    return phrase
        except Exception:
            return None
        return None

    def process_partial_pcm16(self, pcm_bytes: bytes) -> str:
        """Free-form Vosk streaming partial recognizer for live HUD transcript ring."""
        if self._partial_recognizer is None:
            return ""
        try:
            if self._partial_recognizer.AcceptWaveform(pcm_bytes):
                res = json.loads(self._partial_recognizer.Result())
                return str(res.get("text", "")).strip()
            res = json.loads(self._partial_recognizer.PartialResult())
            return str(res.get("partial", "")).strip()
        except Exception:
            return ""

    @staticmethod
    def verify_wake_with_whisper(
        audio_float32: np.ndarray,
        whisper_verifier,
        *,
        hair_trigger: bool = False,
    ) -> tuple[bool, str]:
        """Stage-2 Whisper check on the 1.6s audio ring buffer to suppress false triggers."""
        if audio_float32.size < 1600 or whisper_verifier is None:
            return True, ""
        try:
            text = whisper_verifier.transcribe_audio_array(audio_float32)
            matched = matches_wake_phrase(text, hair_trigger=hair_trigger)
            return (matched is not None), text
        except Exception as exc:
            log.debug("Stage-2 wake verification skipped: %s", exc)
            return True, ""

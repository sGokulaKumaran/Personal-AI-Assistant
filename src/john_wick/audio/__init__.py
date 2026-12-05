"""Audio subsystem: local model manager, wake-word spotter, faster-whisper STT, and multi-voice TTS."""

from john_wick.audio.model_manager import CURATED_VOICES, ModelManager, VoiceProfile
from john_wick.audio.pipeline import AudioPipeline, PipelineState
from john_wick.audio.stt import FasterWhisperSTT
from john_wick.audio.tts import VoiceEngine
from john_wick.audio.wake_word import VoskWakeWordSpotter

__all__ = [
    "AudioPipeline",
    "CURATED_VOICES",
    "FasterWhisperSTT",
    "ModelManager",
    "PipelineState",
    "VoiceEngine",
    "VoiceProfile",
    "VoskWakeWordSpotter",
]

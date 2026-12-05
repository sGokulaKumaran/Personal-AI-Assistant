"""End-to-end synthesized voice verification (@voice) using real Piper + Vosk + Whisper + Router."""

from __future__ import annotations

import numpy as np
import pytest

from john_wick.audio.model_manager import ModelManager
from john_wick.audio.stt import FasterWhisperSTT
from john_wick.audio.tts import VoiceEngine
from john_wick.audio.wake_word import VoskWakeWordSpotter, matches_wake_phrase
from john_wick.config import AppPaths, AppSettings
from john_wick.core.router import ModelRouter
from john_wick.security.vault import EncryptedVault


def _resample_linear(samples_int16: np.ndarray, src_sr: int, dst_sr: int = 16000) -> np.ndarray:
    if src_sr == dst_sr or samples_int16.size == 0:
        return samples_int16
    ratio = dst_sr / float(src_sr)
    new_len = max(1, int(round(samples_int16.size * ratio)))
    x_old = np.linspace(0.0, 1.0, samples_int16.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
    interp = np.interp(x_new, x_old, samples_int16.astype(np.float32))
    return np.clip(interp, -32768.0, 32767.0).astype(np.int16)


@pytest.mark.voice
def test_synthesized_voice_wake_stt_and_routing(tmp_path) -> None:
    paths = AppPaths()
    mm = ModelManager(paths.models_dir)
    if not mm.is_vosk_ready():
        mm.download_vosk_model()
    if not mm.is_voice_neural_ready("jarvis_butler"):
        mm.download_voice("jarvis_butler")

    tts = VoiceEngine(mm)
    spotter = VoskWakeWordSpotter(mm.vosk_dir)
    assert spotter.load(hair_trigger=False) is True

    stt = FasterWhisperSTT(mm.whisper_dir, model_size="base.en")

    # 1. Positive wake phrases ("Hey John", "Hey Wick") & negative ("hello there")
    for phrase, should_wake in [
        ("Hey John.", True),
        ("Hey Wick.", True),
        ("Hello there, how is the weather today.", False),
    ]:
        pcm_raw, sr = tts.synthesize_to_pcm(phrase, voice_id="jarvis_butler")
        pcm_16k = _resample_linear(pcm_raw, sr, 16000)
        # Pad trailing silence so Vosk finalizes the utterance cleanly
        silence = np.zeros(8000, dtype=np.int16)
        stream_pcm = np.concatenate([pcm_16k, silence])

        spotter.reset()
        hit = None
        for idx in range(0, len(stream_pcm), 2048):
            chunk = stream_pcm[idx : idx + 2048].tobytes()
            hit = spotter.process_pcm16(chunk)
            if hit:
                break

        if should_wake:
            assert hit is not None, f"Expected wake hit for '{phrase}'"
            # Stage-2 Whisper confirmation on float32 audio
            f32 = stream_pcm.astype(np.float32) / 32768.0
            ok, heard = spotter.verify_wake_with_whisper(f32, stt, hair_trigger=False)
            assert ok is True, f"Stage-2 Whisper rejected '{phrase}' (heard='{heard}')"
        else:
            assert hit is None, f"Unexpected false wake '{hit}' for negative phrase '{phrase}'"

    # 2. Full command: "Hey John, open downloads" -> Whisper STT -> ModelRouter
    cmd_pcm_raw, cmd_sr = tts.synthesize_to_pcm("Hey John, open downloads.", voice_id="jarvis_butler")
    cmd_16k = _resample_linear(cmd_pcm_raw, cmd_sr, 16000)
    cmd_f32 = np.concatenate([cmd_16k, np.zeros(6000, dtype=np.int16)]).astype(np.float32) / 32768.0

    transcript = stt.transcribe_audio_array(cmd_f32)
    assert "open" in transcript.lower() and "download" in transcript.lower(), f"Bad STT: '{transcript}'"
    assert matches_wake_phrase(transcript, hair_trigger=False) is not None

    vault = EncryptedVault(tmp_path / "vault.enc")
    settings = AppSettings()
    router = ModelRouter(vault, lambda: settings)
    res = router.route_turn(
        utterance="open downloads",
        messages=[{"role": "user", "content": "open downloads"}],
        system_prompt="test",
        whitelist_aliases=["downloads", "documents", "desktop"],
    )
    assert res.output.tool_call is not None
    assert res.output.tool_call.tool_name == "open_whitelisted_target"
    assert res.output.tool_call.alias_or_name == "downloads"

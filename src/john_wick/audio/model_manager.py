"""Automatic HTTPS downloader, SHA-256/resumable asset manager, and wake calibration."""

from __future__ import annotations

import hashlib
import logging
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

log = logging.getLogger("john_wick.models")


@dataclass(frozen=True)
class VoiceProfile:
    voice_id: str
    display_name: str
    gender: str  # "male" | "female"
    description: str
    piper_model_name: str
    onnx_url: str
    json_url: str
    sapi_hints: tuple[str, ...]
    elevenlabs_voice_id: str


CURATED_VOICES: dict[str, VoiceProfile] = {
    "jarvis_butler": VoiceProfile(
        voice_id="jarvis_butler",
        display_name="JARVIS Butler — Refined British (Male)",
        gender="male",
        description="Default calm, composed British butler neural voice.",
        piper_model_name="en_GB-alan-medium",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json",
        sapi_hints=("george", "david", "male"),
        elevenlabs_voice_id="VR6AewLTigWG4xSOukaG",
    ),
    "northern_male": VoiceProfile(
        voice_id="northern_male",
        display_name="Wick Tactical — Northern British (Male)",
        gender="male",
        description="Crisp, grounded Northern English male voice.",
        piper_model_name="en_GB-northern_english_male-medium",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium.onnx.json",
        sapi_hints=("george", "david", "male"),
        elevenlabs_voice_id="pNInz6obpgDQGcFmaJgB",
    ),
    "john_male": VoiceProfile(
        voice_id="john_male",
        display_name="John — Deep Composed (Male)",
        gender="male",
        description="Calm, authoritative American male studio voice.",
        piper_model_name="en_US-ryan-high",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ryan/high/en_US-ryan-high.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ryan/high/en_US-ryan-high.onnx.json",
        sapi_hints=("david", "mark", "male"),
        elevenlabs_voice_id="pNInz6obpgDQGcFmaJgB",
    ),
    "charon_male": VoiceProfile(
        voice_id="charon_male",
        display_name="Charon — Continental Concierge (Male)",
        gender="male",
        description="Polite British male concierge voice.",
        piper_model_name="en_GB-alan-medium",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json",
        sapi_hints=("george", "david", "male"),
        elevenlabs_voice_id="VR6AewLTigWG4xSOukaG",
    ),
    "sofia_female": VoiceProfile(
        voice_id="sofia_female",
        display_name="Sofia — Warm Studio (Female)",
        gender="female",
        description="Clear, expressive American female neural voice.",
        piper_model_name="en_US-lessac-high",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx.json",
        sapi_hints=("zira", "hazel", "female"),
        elevenlabs_voice_id="EXAVITQu4vr4xnSDxMaL",
    ),
    "adjudicator_female": VoiceProfile(
        voice_id="adjudicator_female",
        display_name="The Adjudicator — Crisp Sleek (Female)",
        gender="female",
        description="Precise, composed British female voice.",
        piper_model_name="en_GB-cori-high",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/cori/high/en_GB-cori-high.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/cori/high/en_GB-cori-high.onnx.json",
        sapi_hints=("hazel", "zira", "female"),
        elevenlabs_voice_id="21m00Tcm4TlvDq8ikWAM",
    ),
}

_VOSK_ZIP_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
_PIPER_WIN_ZIP_URL = (
    "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
)


class ModelManager:
    """Manages local offline assets under data/models/ with resumable HTTPS downloads."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.vosk_dir = self.models_dir / "vosk-model-small-en-us-0.15"
        self.piper_dir = self.models_dir / "piper"
        self.piper_voices_dir = self.models_dir / "piper_voices"
        self.whisper_dir = self.models_dir / "whisper"

    @property
    def piper_exe(self) -> Path:
        return self.piper_dir / "piper.exe"

    def is_vosk_ready(self) -> bool:
        return self.vosk_dir.exists() and (self.vosk_dir / "am").exists()

    def is_piper_engine_ready(self) -> bool:
        return self.piper_exe.exists()

    def is_whisper_ready(self, model_size: str = "base.en") -> bool:
        if not self.whisper_dir.exists():
            return False
        slug = f"models--Systran--faster-whisper-{model_size}"
        return (self.whisper_dir / slug).exists()

    def voice_onnx_path(self, voice_id: str) -> Path | None:
        profile = CURATED_VOICES.get(voice_id)
        if not profile:
            return None
        onnx_file = self.piper_voices_dir / f"{profile.piper_model_name}.onnx"
        json_file = self.piper_voices_dir / f"{profile.piper_model_name}.onnx.json"
        if onnx_file.exists() and json_file.exists():
            return onnx_file
        return None

    def is_voice_neural_ready(self, voice_id: str) -> bool:
        return self.is_piper_engine_ready() and self.voice_onnx_path(voice_id) is not None

    def status_snapshot(self, active_voice_id: str = "jarvis_butler", stt_size: str = "base.en") -> dict[str, Any]:
        return {
            "vosk_ready": self.is_vosk_ready(),
            "piper_engine_ready": self.is_piper_engine_ready(),
            "whisper_base_ready": self.is_whisper_ready(stt_size),
            "whisper_tiny_ready": self.is_whisper_ready("tiny.en"),
            "active_voice_ready": self.is_voice_neural_ready(active_voice_id),
            "voices": [
                {
                    "voice_id": vid,
                    "display_name": prof.display_name,
                    "gender": prof.gender,
                    "description": prof.description,
                    "installed": self.is_voice_neural_ready(vid),
                }
                for vid, prof in CURATED_VOICES.items()
            ],
        }

    @staticmethod
    def _download_file(
        url: str,
        dest: Path,
        progress_cb: Callable[[int, str], None] | None = None,
        label: str = "Downloading",
        expected_sha256: str | None = None,
    ) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        existing_bytes = tmp.stat().st_size if tmp.exists() else 0
        headers: dict[str, str] = {}
        if existing_bytes > 0:
            headers["Range"] = f"bytes={existing_bytes}-"

        with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=120.0) as resp:
            if resp.status_code == 416:
                existing_bytes = 0
                tmp.unlink(missing_ok=True)
                with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as fresh_resp:
                    fresh_resp.raise_for_status()
                    ModelManager._stream_to_part(fresh_resp, tmp, 0, progress_cb, label)
            else:
                resp.raise_for_status()
                append = resp.status_code == 206 and existing_bytes > 0
                ModelManager._stream_to_part(
                    resp, tmp, existing_bytes if append else 0, progress_cb, label, append=append
                )

        if expected_sha256:
            digest = hashlib.sha256(tmp.read_bytes()).hexdigest().lower()
            if digest != expected_sha256.lower():
                tmp.unlink(missing_ok=True)
                raise ValueError(f"Checksum mismatch for {dest.name}")

        tmp.replace(dest)
        if progress_cb:
            progress_cb(100, f"{label} complete")

    @staticmethod
    def _stream_to_part(
        resp: httpx.Response,
        tmp: Path,
        offset: int,
        progress_cb: Callable[[int, str], None] | None,
        label: str,
        *,
        append: bool = False,
    ) -> None:
        content_len = int(resp.headers.get("content-length", 0))
        total = offset + content_len if content_len > 0 else 0
        done = offset
        mode = "ab" if append else "wb"
        with tmp.open(mode) as fh:
            for chunk in resp.iter_bytes(chunk_size=65536):
                fh.write(chunk)
                done += len(chunk)
                if progress_cb and total > 0:
                    pct = min(99, int((done / total) * 100))
                    progress_cb(pct, f"{label} ({pct}%)")

    def download_vosk_model(self, progress_cb: Callable[[int, str], None] | None = None) -> Path:
        if self.is_vosk_ready():
            if progress_cb:
                progress_cb(100, "Vosk wake-word model already installed.")
            return self.vosk_dir
        zip_path = self.models_dir / "vosk-small.zip"
        self._download_file(_VOSK_ZIP_URL, zip_path, progress_cb, "Downloading Vosk wake-word model")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(self.models_dir)
        zip_path.unlink(missing_ok=True)
        return self.vosk_dir

    def download_piper_engine(self, progress_cb: Callable[[int, str], None] | None = None) -> Path:
        if self.is_piper_engine_ready():
            if progress_cb:
                progress_cb(100, "Piper neural engine already installed.")
            return self.piper_exe
        zip_path = self.models_dir / "piper_win.zip"
        self._download_file(_PIPER_WIN_ZIP_URL, zip_path, progress_cb, "Downloading Piper TTS engine")
        extract_tmp = self.models_dir / "_piper_extract"
        if extract_tmp.exists():
            shutil.rmtree(extract_tmp)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_tmp)
        zip_path.unlink(missing_ok=True)
        src_dir = extract_tmp / "piper"
        if not src_dir.exists():
            src_dir = extract_tmp
        self.piper_dir.mkdir(parents=True, exist_ok=True)
        for item in src_dir.iterdir():
            target = self.piper_dir / item.name
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            shutil.move(str(item), str(target))
        shutil.rmtree(extract_tmp, ignore_errors=True)
        return self.piper_exe

    def download_voice(
        self, voice_id: str, progress_cb: Callable[[int, str], None] | None = None
    ) -> Path:
        profile = CURATED_VOICES[voice_id]
        self.download_piper_engine(progress_cb)
        self.piper_voices_dir.mkdir(parents=True, exist_ok=True)
        onnx_dest = self.piper_voices_dir / f"{profile.piper_model_name}.onnx"
        json_dest = self.piper_voices_dir / f"{profile.piper_model_name}.onnx.json"
        if not onnx_dest.exists():
            self._download_file(
                profile.onnx_url,
                onnx_dest,
                progress_cb,
                f"Downloading {profile.display_name}",
            )
        if not json_dest.exists():
            self._download_file(
                profile.json_url,
                json_dest,
                progress_cb,
                f"Downloading {profile.display_name} config",
            )
        return onnx_dest

    def download_whisper_model(
        self, model_size: str = "base.en", progress_cb: Callable[[int, str], None] | None = None
    ) -> None:
        if progress_cb:
            progress_cb(15, f"Downloading Whisper '{model_size}' (int8 CPU)...")
        from faster_whisper import WhisperModel

        self.whisper_dir.mkdir(parents=True, exist_ok=True)
        WhisperModel(model_size, device="cpu", compute_type="int8", download_root=str(self.whisper_dir))
        if progress_cb:
            progress_cb(100, f"Whisper '{model_size}' ready.")

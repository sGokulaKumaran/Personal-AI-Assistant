"""Windows DPAPI + HKDF-SHA256 + AES-256-GCM Encrypted API Vault.

All API secrets live exclusively inside `data/vault.enc`. Plaintext `.env`
files or OS environment variables are intentionally ignored for API keys.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import secrets
from pathlib import Path
from typing import Iterable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

SUPPORTED_PROVIDERS = (
    "gemini",
    "groq",
    "openrouter",
    "openai_compat",
    "tavily",
    "elevenlabs",
)

_VAULT_FORMAT_VERSION = 1
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_VAULT_AAD = b"john_wick.continental.vault.v1"


class VaultError(Exception):
    """Base error for encrypted vault failures."""


class VaultLockedError(VaultError):
    """Raised when an optional Vault PIN is enabled and has not been unlocked."""


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


if os.name == "nt":
    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),  # pDataIn
        wintypes.LPCWSTR,  # szDataDescr
        ctypes.POINTER(_DATA_BLOB),  # pOptionalEntropy
        ctypes.c_void_p,  # pvReserved
        ctypes.c_void_p,  # pPromptStruct
        wintypes.DWORD,  # dwFlags
        ctypes.POINTER(_DATA_BLOB),  # pDataOut
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL

    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),  # pDataIn
        ctypes.POINTER(wintypes.LPWSTR),  # ppszDataDescr
        ctypes.POINTER(_DATA_BLOB),  # pOptionalEntropy
        ctypes.c_void_p,  # pvReserved
        ctypes.c_void_p,  # pPromptStruct
        wintypes.DWORD,  # dwFlags
        ctypes.POINTER(_DATA_BLOB),  # pDataOut
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL

    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p


def dpapi_protect(plaintext: bytes, entropy: bytes = b"JohnWickVaultEntropyV1") -> bytes:
    """Encrypt bytes with Windows DPAPI bound to the current user session."""
    if os.name != "nt":
        raise VaultError("Windows DPAPI is only available on Windows.")
    in_buf = (ctypes.c_ubyte * len(plaintext)).from_buffer_copy(plaintext)
    ent_buf = (ctypes.c_ubyte * len(entropy)).from_buffer_copy(entropy)
    blob_in = _DATA_BLOB(len(plaintext), in_buf)
    blob_ent = _DATA_BLOB(len(entropy), ent_buf)
    blob_out = _DATA_BLOB()

    ok = _crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "JohnWickVaultMasterKey",
        ctypes.byref(blob_ent),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise VaultError(f"DPAPI CryptProtectData failed (WinError {err}).")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        if blob_out.pbData:
            _kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def dpapi_unprotect(ciphertext: bytes, entropy: bytes = b"JohnWickVaultEntropyV1") -> bytes:
    """Decrypt bytes previously encrypted with Windows DPAPI."""
    if os.name != "nt":
        raise VaultError("Windows DPAPI is only available on Windows.")
    in_buf = (ctypes.c_ubyte * len(ciphertext)).from_buffer_copy(ciphertext)
    ent_buf = (ctypes.c_ubyte * len(entropy)).from_buffer_copy(entropy)
    blob_in = _DATA_BLOB(len(ciphertext), in_buf)
    blob_ent = _DATA_BLOB(len(entropy), ent_buf)
    blob_out = _DATA_BLOB()

    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        ctypes.byref(blob_ent),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise VaultError(f"DPAPI CryptUnprotectData failed (WinError {err}).")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        if blob_out.pbData:
            _kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def _derive_pin_digest(pin: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=200_000,
    )
    return kdf.derive(pin.encode("utf-8"))


def _derive_aes_key(master_key: bytes, salt: bytes) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=_VAULT_AAD,
    )
    return hkdf.derive(master_key)


class EncryptedVault:
    """Manages encrypted API credentials inside `data/vault.enc`."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path
        self._unlocked_pin_verified: bool = False
        self._cached_secrets: dict[str, str] = {}
        self._pin_salt: bytes | None = None
        self._pin_hash: bytes | None = None
        self._loaded: bool = False

    @property
    def has_pin(self) -> bool:
        if not self._loaded:
            self._peek_metadata()
        return self._pin_hash is not None

    @property
    def is_ui_unlocked(self) -> bool:
        return (not self.has_pin) or self._unlocked_pin_verified

    def _peek_metadata(self) -> None:
        if not self.vault_path.exists():
            self._pin_salt = None
            self._pin_hash = None
            return
        try:
            envelope = json.loads(self.vault_path.read_text(encoding="utf-8"))
            if envelope.get("pin_salt") and envelope.get("pin_hash"):
                self._pin_salt = base64.b64decode(envelope["pin_salt"])
                self._pin_hash = base64.b64decode(envelope["pin_hash"])
            else:
                self._pin_salt = None
                self._pin_hash = None
        except (OSError, ValueError, KeyError) as exc:
            raise VaultError(f"Vault metadata corrupted: {exc}") from exc

    def _load_payload(self) -> dict[str, str]:
        if not self.vault_path.exists():
            self._cached_secrets = {}
            self._loaded = True
            return {}
        try:
            envelope = json.loads(self.vault_path.read_text(encoding="utf-8"))
            if envelope.get("version") != _VAULT_FORMAT_VERSION:
                raise VaultError("Unsupported vault format version.")
            wrapped_key = base64.b64decode(envelope["dpapi_wrapped_key"])
            hkdf_salt = base64.b64decode(envelope["hkdf_salt"])
            nonce = base64.b64decode(envelope["nonce"])
            ciphertext = base64.b64decode(envelope["ciphertext"])

            if envelope.get("pin_salt") and envelope.get("pin_hash"):
                self._pin_salt = base64.b64decode(envelope["pin_salt"])
                self._pin_hash = base64.b64decode(envelope["pin_hash"])
            else:
                self._pin_salt = None
                self._pin_hash = None

            master_key = dpapi_unprotect(wrapped_key)
            aes_key = _derive_aes_key(master_key, hkdf_salt)
            plaintext = AESGCM(aes_key).decrypt(nonce, ciphertext, _VAULT_AAD)
            data = json.loads(plaintext.decode("utf-8"))
            if not isinstance(data, dict):
                raise VaultError("Vault payload is not a JSON object.")
            cleaned = {str(k): str(v) for k, v in data.items() if str(v).strip()}
            self._cached_secrets = cleaned
            self._loaded = True
            return dict(cleaned)
        except InvalidTag as exc:
            raise VaultError("Vault integrity check failed (tampered or invalid key).") from exc
        except (OSError, ValueError, KeyError) as exc:
            if isinstance(exc, VaultError):
                raise
            raise VaultError(f"Failed to read encrypted vault: {exc}") from exc

    def _save_payload(self, secrets_map: dict[str, str]) -> None:
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        master_key = secrets.token_bytes(32)
        hkdf_salt = secrets.token_bytes(16)
        nonce = secrets.token_bytes(12)
        aes_key = _derive_aes_key(master_key, hkdf_salt)
        raw_json = json.dumps(secrets_map, sort_keys=True).encode("utf-8")
        ciphertext = AESGCM(aes_key).encrypt(nonce, raw_json, _VAULT_AAD)
        wrapped_key = dpapi_protect(master_key)

        envelope: dict[str, object] = {
            "version": _VAULT_FORMAT_VERSION,
            "kdf": "DPAPI+HKDF-SHA256+AES-256-GCM",
            "dpapi_wrapped_key": base64.b64encode(wrapped_key).decode("ascii"),
            "hkdf_salt": base64.b64encode(hkdf_salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
            "pin_salt": base64.b64encode(self._pin_salt).decode("ascii") if self._pin_salt else None,
            "pin_hash": base64.b64encode(self._pin_hash).decode("ascii") if self._pin_hash else None,
        }
        tmp_path = self.vault_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
        tmp_path.replace(self.vault_path)
        self._cached_secrets = dict(secrets_map)
        self._loaded = True

    def ensure_loaded(self) -> dict[str, str]:
        if not self._loaded:
            return self._load_payload()
        return dict(self._cached_secrets)

    def unlock_with_pin(self, pin: str) -> bool:
        self.ensure_loaded()
        if not self._pin_hash or not self._pin_salt:
            self._unlocked_pin_verified = True
            return True
        candidate = _derive_pin_digest(pin, self._pin_salt)
        if secrets.compare_digest(candidate, self._pin_hash):
            self._unlocked_pin_verified = True
            return True
        return False

    def lock_ui(self) -> None:
        if self.has_pin:
            self._unlocked_pin_verified = False

    def set_pin(self, new_pin: str | None) -> None:
        secrets_map = self.ensure_loaded()
        if not self.is_ui_unlocked:
            raise VaultLockedError("Unlock the Vault with your current PIN before changing it.")
        if new_pin is None or not new_pin.strip():
            self._pin_salt = None
            self._pin_hash = None
            self._unlocked_pin_verified = True
        else:
            salt = secrets.token_bytes(16)
            self._pin_salt = salt
            self._pin_hash = _derive_pin_digest(new_pin.strip(), salt)
            self._unlocked_pin_verified = True
        self._save_payload(secrets_map)

    def set_secret(self, provider: str, api_key: str) -> None:
        if not self.is_ui_unlocked:
            raise VaultLockedError("Vault PIN required to modify encrypted API keys.")
        norm = provider.strip().lower()
        if norm not in SUPPORTED_PROVIDERS:
            raise VaultError(f"Unsupported provider '{provider}'.")
        secrets_map = self.ensure_loaded()
        cleaned = api_key.strip()
        if not cleaned:
            secrets_map.pop(norm, None)
        else:
            secrets_map[norm] = cleaned
        self._save_payload(secrets_map)

    def delete_secret(self, provider: str) -> None:
        self.set_secret(provider, "")

    def get_secret(self, provider: str) -> str | None:
        """Internal runtime accessor for model providers (works on boot in Always-On mode)."""
        secrets_map = self.ensure_loaded()
        return secrets_map.get(provider.strip().lower())

    def has_secret(self, provider: str) -> bool:
        return bool(self.get_secret(provider))

    def list_configured_providers(self) -> list[str]:
        secrets_map = self.ensure_loaded()
        return sorted(secrets_map.keys())

    def mask_secret(self, provider: str) -> str:
        val = self.get_secret(provider)
        if not val:
            return ""
        if len(val) <= 8:
            return "*" * len(val)
        return f"{val[:4]}...{val[-4:]}"

    def active_secret_values(self) -> list[str]:
        """Used exclusively by logging SecretRedactingFilter."""
        if not self._loaded and not self.vault_path.exists():
            return []
        try:
            secrets_map = self.ensure_loaded()
            return list(secrets_map.values())
        except VaultError:
            return []

    def clear_all(self, providers: Iterable[str] | None = None) -> None:
        if not self.is_ui_unlocked:
            raise VaultLockedError("Vault PIN required to clear API keys.")
        secrets_map = self.ensure_loaded()
        if providers is None:
            secrets_map.clear()
        else:
            for p in providers:
                secrets_map.pop(p.strip().lower(), None)
        self._save_payload(secrets_map)

"""Path canonicalization, traversal protection, and Windows-specific path safety checks."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


_DOS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

_SHELL_META_RE = re.compile(r"[|&;<>`$\r\n\x00]")


@dataclass(frozen=True)
class PathSafetyResult:
    is_valid: bool
    resolved_path: Path | None
    reason: str
    is_protected_system_path: bool = False
    has_reparse_escape: bool = False


def expand_env_path(raw_path: str) -> str:
    return os.path.expandvars(os.path.expanduser(raw_path.strip()))


def _is_reparse_point(path: Path) -> bool:
    if os.name != "nt":
        return path.is_symlink()
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        file_attr_reparse_point = 0x0400
        return bool(getattr(st, "st_file_attributes", 0) & file_attr_reparse_point)
    except OSError:
        return False


def is_within_allowed_roots(candidate: Path, allowed_roots: Iterable[Path]) -> bool:
    resolved_candidate = candidate.resolve(strict=False)
    for root in allowed_roots:
        resolved_root = root.resolve(strict=False)
        if resolved_candidate == resolved_root or resolved_candidate.is_relative_to(resolved_root):
            return True
    return False


def is_protected_system_path(candidate: Path, extra_protected: Iterable[Path] = ()) -> bool:
    resolved = Path(os.path.realpath(candidate))
    protected_roots: list[Path] = []

    windir = os.environ.get("WINDIR", r"C:\Windows")
    protected_roots.append(Path(windir).resolve(strict=False))
    sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
    protected_roots.append(Path(sys_drive, "Windows").resolve(strict=False))

    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    protected_roots.append((Path(prog_files) / "WindowsApps").resolve(strict=False))

    for extra in extra_protected:
        protected_roots.append(Path(os.path.realpath(extra)))

    for p_root in protected_roots:
        if resolved == p_root or resolved.is_relative_to(p_root):
            return True
    return False


def sanitize_and_validate_path(
    raw_path: str,
    *,
    allowed_roots: Iterable[Path] = (),
    extra_protected_paths: Iterable[Path] = (),
    require_within_roots: bool = False,
) -> PathSafetyResult:
    """Canonicalize a path and block traversal, UNC shares, device names, and symlink escapes."""
    if not raw_path or not isinstance(raw_path, str):
        return PathSafetyResult(False, None, "Empty path provided.")

    if _SHELL_META_RE.search(raw_path):
        return PathSafetyResult(False, None, "Path contains forbidden control or shell characters.")

    expanded = expand_env_path(raw_path)

    # Block UNC shares and Windows device namespaces
    if expanded.startswith("\\\\") or expanded.startswith("//"):
        return PathSafetyResult(False, None, "UNC network and Windows device namespaces are blocked.")

    # Reject reserved DOS device filenames anywhere in components
    parts = Path(expanded).parts
    for part in parts:
        stem = Path(part).stem.upper()
        if stem in _DOS_RESERVED_NAMES:
            return PathSafetyResult(False, None, f"Reserved DOS device name '{stem}' is blocked.")

    try:
        lexical_path = Path(expanded)
        resolved = lexical_path.resolve(strict=False)
        real_path = Path(os.path.realpath(resolved))
    except (OSError, RuntimeError, ValueError) as exc:
        return PathSafetyResult(False, None, f"Invalid path syntax: {exc}")

    # Detect reparse/symlink point that jumps to a different real location
    reparse_escape = False
    roots_list = [Path(expand_env_path(str(r))).resolve(strict=False) for r in allowed_roots]
    if _is_reparse_point(lexical_path) or real_path != resolved:
        if roots_list and not is_within_allowed_roots(real_path, roots_list):
            reparse_escape = True
            return PathSafetyResult(
                False,
                real_path,
                "Symlink/junction escape outside allowed directories is blocked.",
                has_reparse_escape=True,
            )

    protected = is_protected_system_path(real_path, extra_protected=extra_protected_paths)

    if require_within_roots:
        if not roots_list or not is_within_allowed_roots(real_path, roots_list):
            return PathSafetyResult(
                False,
                real_path,
                "Path escapes allowed base directories.",
                is_protected_system_path=protected,
                has_reparse_escape=reparse_escape,
            )

    return PathSafetyResult(
        True,
        real_path,
        "Path validated.",
        is_protected_system_path=protected,
        has_reparse_escape=reparse_escape,
    )

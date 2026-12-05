"""Hardened Application, Folder, and Confirmation-Gated Recycle-Bin Executor.

SECURITY INVARIANT:
This module NEVER imports or calls os.remove, os.unlink, shutil.rmtree,
os.system, or subprocess with shell=True.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from send2trash import send2trash

from john_wick.security.policy_gate import ConfirmationReceipt


class AppLauncher:
    """Safely opens pre-validated targets and confirmation-gated Recycle Bin items."""

    @staticmethod
    def _launch_path(resolved_path: Path, is_app: bool) -> tuple[bool, str]:
        if not resolved_path.exists():
            return False, f"Target not found on disk: {resolved_path}"

        try:
            if resolved_path.is_dir() or resolved_path.suffix.lower() == ".lnk":
                if os.name == "nt":
                    os.startfile(str(resolved_path))  # type: ignore[attr-defined]
                else:
                    subprocess.Popen(["xdg-open", str(resolved_path)], shell=False, close_fds=True)
                return True, f"Opened {resolved_path.name}."

            if is_app or resolved_path.suffix.lower() in (".exe", ".bat", ".cmd", ".msc"):
                subprocess.Popen(
                    [str(resolved_path)],
                    shell=False,
                    close_fds=True,
                    cwd=str(resolved_path.parent),
                )
                return True, f"Launched {resolved_path.name}."

            if os.name == "nt":
                os.startfile(str(resolved_path))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(resolved_path)], shell=False, close_fds=True)
            return True, f"Opened {resolved_path.name}."
        except OSError as exc:
            return False, f"Failed to launch {resolved_path.name}: {exc}"

    def launch_whitelisted(self, resolved_path: Path, *, is_app: bool = False) -> tuple[bool, str]:
        return self._launch_path(resolved_path, is_app=is_app)

    def open_confirmed_unlisted(
        self, resolved_path: Path, receipt: ConfirmationReceipt
    ) -> tuple[bool, str]:
        if not receipt.is_valid_for("open_unlisted_path", str(resolved_path)):
            return False, "Missing or expired mouse confirmation receipt."
        return self._launch_path(resolved_path, is_app=resolved_path.is_file())

    def trash_confirmed_path(
        self, resolved_path: Path, receipt: ConfirmationReceipt
    ) -> tuple[bool, str]:
        """Move target strictly to Recycle Bin after verifying an unforgeable mouse receipt."""
        if not receipt.is_valid_for("trash_item", str(resolved_path)):
            return False, "Missing or expired mouse confirmation receipt."
        if not resolved_path.exists():
            return False, f"Target no longer exists: {resolved_path}"
        try:
            send2trash(str(resolved_path))
            return True, f"Moved '{resolved_path.name}' to the Recycle Bin."
        except Exception as exc:
            return False, f"Failed to move item to Recycle Bin: {exc}"

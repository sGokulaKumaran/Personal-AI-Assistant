"""Whitelist JSON management and Windows Start Menu / User Folder discovery."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from john_wick.security.path_guard import expand_env_path, sanitize_and_validate_path


@dataclass(frozen=True)
class WhitelistEntry:
    alias: str
    aliases: tuple[str, ...]
    raw_path: str
    resolved_path: Path
    description: str
    is_app: bool


@dataclass(frozen=True)
class DiscoveredItem:
    name: str
    raw_path: str
    is_app: bool
    category: str


class WhitelistManager:
    """Manages config/whitelist.json entries and Start Menu app discovery."""

    def __init__(self, whitelist_path: Path) -> None:
        self.whitelist_path = whitelist_path
        self._data: dict[str, Any] = {"allowed_base_dirs": [], "folders": [], "apps": []}
        self.reload()

    def reload(self) -> None:
        if not self.whitelist_path.exists():
            self._data = {"allowed_base_dirs": [], "folders": [], "apps": []}
            return
        try:
            self._data = json.loads(self.whitelist_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._data = {"allowed_base_dirs": [], "folders": [], "apps": []}

    def save(self) -> None:
        self.whitelist_path.parent.mkdir(parents=True, exist_ok=True)
        self.whitelist_path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def get_allowed_roots(self) -> list[Path]:
        roots: list[Path] = []
        for raw in self._data.get("allowed_base_dirs", []):
            res = sanitize_and_validate_path(str(raw), require_within_roots=False)
            if res.is_valid and res.resolved_path is not None:
                roots.append(res.resolved_path)
        return roots

    def list_entries(self) -> list[WhitelistEntry]:
        entries: list[WhitelistEntry] = []
        for section, is_app in (("folders", False), ("apps", True)):
            for item in self._data.get(section, []):
                alias = str(item.get("alias", "")).strip()
                raw_path = str(item.get("path", "")).strip()
                if not alias or not raw_path:
                    continue
                resolved = Path(expand_env_path(raw_path)).resolve(strict=False)
                aliases = tuple(str(a).strip().lower() for a in item.get("aliases", []) if str(a).strip())
                entries.append(
                    WhitelistEntry(
                        alias=alias,
                        aliases=aliases,
                        raw_path=raw_path,
                        resolved_path=resolved,
                        description=str(item.get("description", "")),
                        is_app=is_app,
                    )
                )
        return entries

    def list_all_aliases(self) -> list[str]:
        return [e.alias for e in self.list_entries()]

    def resolve_target(self, alias_or_name: str, target_type: str = "auto") -> WhitelistEntry | None:
        needle = (alias_or_name or "").strip().lower()
        if not needle:
            return None

        candidates = self.list_entries()
        if target_type == "app":
            candidates = [c for c in candidates if c.is_app]
        elif target_type == "folder":
            candidates = [c for c in candidates if not c.is_app]

        for entry in candidates:
            if entry.alias.lower() == needle or needle in entry.aliases:
                return entry

        # Fuzzy substring fallback strictly within whitelist
        for entry in candidates:
            if needle in entry.alias.lower() or any(needle in a for a in entry.aliases):
                return entry
        return None

    def add_entry(
        self,
        *,
        alias: str,
        raw_path: str,
        is_app: bool,
        description: str = "",
        add_base_dir: bool = False,
    ) -> None:
        section = "apps" if is_app else "folders"
        items = self._data.setdefault(section, [])
        clean_alias = alias.strip().lower()
        # Replace existing alias if present
        items[:] = [i for i in items if str(i.get("alias", "")).strip().lower() != clean_alias]
        items.append(
            {
                "alias": clean_alias,
                "aliases": [],
                "path": raw_path.strip(),
                "description": description.strip(),
            }
        )
        if add_base_dir and not is_app:
            bases = self._data.setdefault("allowed_base_dirs", [])
            if raw_path.strip() not in bases:
                bases.append(raw_path.strip())
        self.save()

    def remove_entry(self, alias: str, is_app: bool) -> bool:
        section = "apps" if is_app else "folders"
        items = self._data.get(section, [])
        before = len(items)
        items[:] = [i for i in items if str(i.get("alias", "")).strip().lower() != alias.strip().lower()]
        if len(items) != before:
            self.save()
            return True
        return False

    @staticmethod
    def scan_installed_apps_and_folders(limit: int = 80) -> list[DiscoveredItem]:
        """Discover standard user folders and Windows Start Menu shortcuts (.lnk)."""
        found: list[DiscoveredItem] = []
        seen: set[str] = set()

        user_profile = os.environ.get("USERPROFILE", str(Path.home()))
        for folder_name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
            cand = Path(user_profile) / folder_name
            if cand.exists():
                found.append(
                    DiscoveredItem(
                        name=folder_name.lower(),
                        raw_path=str(cand),
                        is_app=False,
                        category="User Folder",
                    )
                )
                seen.add(folder_name.lower())

        start_dirs = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        ]
        for root in start_dirs:
            if not root.exists():
                continue
            try:
                for lnk in root.rglob("*.lnk"):
                    stem = lnk.stem.strip()
                    lower_stem = stem.lower()
                    if (
                        not stem
                        or "uninstall" in lower_stem
                        or "readme" in lower_stem
                        or "help" in lower_stem
                        or lower_stem in seen
                    ):
                        continue
                    seen.add(lower_stem)
                    found.append(
                        DiscoveredItem(
                            name=stem,
                            raw_path=str(lnk),
                            is_app=True,
                            category="Start Menu App",
                        )
                    )
                    if len(found) >= limit:
                        return found
            except OSError:
                continue

        return found

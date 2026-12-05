"""Shared pytest fixtures for John Wick security and integration tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from john_wick.config import AppPaths, AppSettings
from john_wick.execution.app_launcher import AppLauncher
from john_wick.execution.loadouts import LoadoutRunner
from john_wick.execution.system_tools import SystemTools
from john_wick.execution.web_engine import WebEngine
from john_wick.execution.whitelist_manager import WhitelistManager
from john_wick.security.policy_gate import SecurityPolicyGate
from john_wick.security.vault import EncryptedVault
from john_wick.storage.audit_ledger import AuditLedger
from john_wick.storage.database import DatabaseManager
from john_wick.storage.reminder_store import ReminderStore


@pytest.fixture()
def isolated_env(tmp_path: Path):
    """Creates an isolated workspace with temp data, whitelist, DB, and vault."""
    root = tmp_path / "app"
    data = tmp_path / "data"
    safe_root = tmp_path / "safe_root"
    safe_root.mkdir(parents=True, exist_ok=True)
    (safe_root / "notes.txt").write_text("Continental test file", encoding="utf-8")

    paths = AppPaths(root_dir=root, data_dir=data)
    paths.ensure_dirs()

    whitelist_data = {
        "allowed_base_dirs": [str(safe_root)],
        "folders": [
            {
                "alias": "safe_docs",
                "aliases": ["docs"],
                "path": str(safe_root),
                "description": "Isolated safe folder",
            }
        ],
        "apps": [],
    }
    paths.whitelist_path.write_text(json.dumps(whitelist_data), encoding="utf-8")
    paths.loadouts_path.write_text(
        json.dumps(
            {
                "loadouts": [
                    {
                        "name": "Test Loadout",
                        "aliases": ["test"],
                        "description": "Test",
                        "apps": [],
                        "folders": ["safe_docs"],
                        "urls": ["https://example.com"],
                        "timer_minutes": 5,
                        "timer_label": "Test Timer",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    vault = EncryptedVault(paths.vault_path)
    db = DatabaseManager(paths.db_path)
    reminders = ReminderStore(db)
    audit = AuditLedger(db)
    gate = SecurityPolicyGate(paths.vault_path, paths.db_path)
    whitelist = WhitelistManager(paths.whitelist_path)
    launcher = AppLauncher()
    web = WebEngine()
    loadouts = LoadoutRunner(
        loadouts_path=paths.loadouts_path,
        whitelist=whitelist,
        launcher=launcher,
        web=web,
        reminders=reminders,
        policy_gate=gate,
    )
    yield {
        "paths": paths,
        "safe_root": safe_root,
        "vault": vault,
        "db": db,
        "reminders": reminders,
        "audit": audit,
        "gate": gate,
        "whitelist": whitelist,
        "launcher": launcher,
        "web": web,
        "loadouts": loadouts,
        "system_tools": SystemTools(),
        "settings": AppSettings(),
    }
    db.close()

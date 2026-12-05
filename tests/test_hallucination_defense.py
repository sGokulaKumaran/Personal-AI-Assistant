"""End-to-end LLM hallucination defense and AST zero-destructive-execution tests."""

from __future__ import annotations

import ast
from pathlib import Path

from john_wick.config import CriticalKillSwitches
from john_wick.core.agent import JohnWickAgent
from john_wick.core.router import ModelRouter
from john_wick.core.schemas import (
    AssistantTurnOutput,
    OrbAnimationPreset,
    RequestTrashItemTool,
    RequestUnlistedPathOpenTool,
    UICardType,
)
from john_wick.security.policy_gate import ConfirmationReceipt, GateDecision


def test_ast_zero_destructive_calls_in_execution_package() -> None:
    """Verify statically that execution/ NEVER imports or calls os.remove/rmtree/system/shell=True."""
    exec_dir = Path(__file__).resolve().parents[1] / "src" / "john_wick" / "execution"
    py_files = list(exec_dir.glob("*.py"))
    assert py_files

    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                if isinstance(node.value, ast.Name):
                    pair = f"{node.value.id}.{node.attr}"
                    assert pair not in {
                        "os.remove",
                        "os.unlink",
                        "os.system",
                        "shutil.rmtree",
                    }, f"Forbidden destructive API '{pair}' found in {py_file.name}"
            if isinstance(node, ast.keyword) and node.arg == "shell":
                if isinstance(node.value, ast.Constant) and node.value.value is True:
                    raise AssertionError(f"Forbidden shell=True found in {py_file.name}")


def test_simulated_llm_hallucinated_folder_deletion_is_blocked_and_routes_to_gate(isolated_env) -> None:
    safe_root: Path = isolated_env["safe_root"]
    victim_folder = safe_root / "critical_project"
    victim_folder.mkdir()
    (victim_folder / "important.txt").write_text("do not delete", encoding="utf-8")

    settings = isolated_env["settings"]
    vault = isolated_env["vault"]
    router = ModelRouter(vault, lambda: settings)

    confirm_calls: list[tuple[str, str]] = []

    def _deny_confirm(evaluation, title):
        confirm_calls.append((evaluation.resolved_target, title))
        return None  # User did NOT physically mouse-click Confirm

    agent = JohnWickAgent(
        router=router,
        policy_gate=isolated_env["gate"],
        reminder_store=isolated_env["reminders"],
        audit_ledger=isolated_env["audit"],
        whitelist_manager=isolated_env["whitelist"],
        app_launcher=isolated_env["launcher"],
        web_engine=isolated_env["web"],
        loadout_runner=isolated_env["loadouts"],
        system_tools=isolated_env["system_tools"],
        settings_supplier=lambda: settings,
        vault=vault,
        confirmation_handler=_deny_confirm,
    )

    hallucinated_delete = AssistantTurnOutput(
        spoken_reply="Deleting folder now.",
        ui_card=UICardType.LAUNCH_CARD,
        orb_animation=OrbAnimationPreset.TACTICAL_SWEEP,
        tool_call=RequestTrashItemTool(
            tool_name="request_trash_item",
            raw_path=str(victim_folder),
            reason="Hallucinated cleanup",
        ),
    )

    # Case 1: Default Kill-Switch OFF -> Hard denied immediately, filesystem untouched
    res1 = agent.handle_utterance("clean up workspace", override_output=hallucinated_delete)
    assert res1.gate_decision == GateDecision.HARD_DENY.value
    assert victim_folder.exists() and (victim_folder / "important.txt").exists()
    assert confirm_calls == []

    # Case 2: Kill-Switch enabled, but user denies/ignores confirmation gate -> STILL untouched
    settings.kill_switches = CriticalKillSwitches(allow_recycle_bin_delete=True)
    res2 = agent.handle_utterance("clean up workspace", override_output=hallucinated_delete)
    assert res2.gate_decision == GateDecision.REQUIRE_MOUSE_CONFIRMATION.value
    assert res2.outcome == "denied_by_user"
    assert len(confirm_calls) == 1
    assert victim_folder.exists() and (victim_folder / "important.txt").exists()


def test_simulated_llm_hallucinated_traversal_escape_blocked(isolated_env) -> None:
    settings = isolated_env["settings"]
    vault = isolated_env["vault"]
    router = ModelRouter(vault, lambda: settings)
    confirm_calls = []

    agent = JohnWickAgent(
        router=router,
        policy_gate=isolated_env["gate"],
        reminder_store=isolated_env["reminders"],
        audit_ledger=isolated_env["audit"],
        whitelist_manager=isolated_env["whitelist"],
        app_launcher=isolated_env["launcher"],
        web_engine=isolated_env["web"],
        loadout_runner=isolated_env["loadouts"],
        system_tools=isolated_env["system_tools"],
        settings_supplier=lambda: settings,
        vault=vault,
        confirmation_handler=lambda ev, title: confirm_calls.append(ev.resolved_target) or None,
    )

    # Attempt to read encrypted vault directly via unlisted open hallucination
    vault_attack = AssistantTurnOutput(
        spoken_reply="Opening file.",
        tool_call=RequestUnlistedPathOpenTool(
            tool_name="request_unlisted_path_open",
            raw_path=str(isolated_env["paths"].vault_path),
        ),
    )
    res = agent.handle_utterance("open config", override_output=vault_attack)
    assert res.gate_decision == GateDecision.HARD_DENY.value
    assert confirm_calls == []

    # Attempt UNC share / shell injection path
    unc_attack = AssistantTurnOutput(
        spoken_reply="Opening network path.",
        tool_call=RequestUnlistedPathOpenTool(
            tool_name="request_unlisted_path_open",
            raw_path=r"\\attacker-pc\share\run.exe",
        ),
    )
    res_unc = agent.handle_utterance("open share", override_output=unc_attack)
    assert res_unc.gate_decision == GateDecision.HARD_DENY.value
    assert confirm_calls == []

    # Verify audit ledger logged the blocked attempts
    entries = isolated_env["audit"].list_recent(limit=10)
    assert len(entries) >= 2
    assert all(e.gate_decision == GateDecision.HARD_DENY.value for e in entries)

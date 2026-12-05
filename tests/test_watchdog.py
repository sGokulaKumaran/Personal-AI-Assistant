"""Tests for sidecar stdin handshake, READY output, and parent-PID watchdog termination."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def test_sidecar_parent_watchdog_exits_when_parent_dies(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    py = sys.executable

    parent = subprocess.Popen(
        [py, "-c", "import time; time.sleep(15)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    sidecar = subprocess.Popen(
        [py, "-m", "john_wick.sidecar_main", "--dev", "--data-dir", str(tmp_path / "data")],
        cwd=str(root),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        hs = json.dumps({"tokens": {"hud": "tok123"}, "parent_pid": parent.pid, "dev": True}) + "\n"
        assert sidecar.stdin is not None
        sidecar.stdin.write(hs)
        sidecar.stdin.flush()

        assert sidecar.stdout is not None
        ready_line = sidecar.stdout.readline().strip()
        if not ready_line:
            err = sidecar.stderr.read() if sidecar.stderr else ""
            raise AssertionError(f"Expected READY line, got empty. stderr={err}")
        assert ready_line.startswith("READY ")
        info = json.loads(ready_line.removeprefix("READY "))
        assert isinstance(info["port"], int) and info["port"] > 0

        # Kill parent and verify sidecar exits automatically within 3s
        parent.kill()
        parent.wait(timeout=3.0)
        t0 = time.monotonic()
        rc = sidecar.wait(timeout=3.5)
        assert rc is not None
        assert (time.monotonic() - t0) < 3.5
    finally:
        if sidecar.poll() is None:
            sidecar.kill()
        if parent.poll() is None:
            parent.kill()

"""Laptop telemetry (CPU, RAM, Disk, Battery, Network) and opt-in Windows clipboard reader."""

from __future__ import annotations

import time
from typing import Any

import psutil


_LAST_NET = {"ts": 0.0, "sent": 0, "recv": 0}


class SystemTools:
    """Provides non-destructive hardware telemetry and opt-in clipboard snapshots."""

    @staticmethod
    def get_telemetry() -> dict[str, Any]:
        cpu = psutil.cpu_percent(interval=0.05)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        batt = psutil.sensors_battery()

        net = psutil.net_io_counters()
        now = time.monotonic()
        up_kbps = 0.0
        down_kbps = 0.0
        if _LAST_NET["ts"] > 0 and now > _LAST_NET["ts"]:
            dt = now - _LAST_NET["ts"]
            up_kbps = max(0.0, (net.bytes_sent - _LAST_NET["sent"]) / dt / 1024.0)
            down_kbps = max(0.0, (net.bytes_recv - _LAST_NET["recv"]) / dt / 1024.0)
        _LAST_NET["ts"] = now
        _LAST_NET["sent"] = net.bytes_sent
        _LAST_NET["recv"] = net.bytes_recv

        return {
            "cpu_percent": round(float(cpu), 1),
            "ram_percent": round(float(mem.percent), 1),
            "ram_used_gb": round(mem.used / (1024**3), 1),
            "ram_total_gb": round(mem.total / (1024**3), 1),
            "disk_percent": round(float(disk.percent), 1),
            "battery_percent": int(batt.percent) if batt else None,
            "power_plugged": bool(batt.power_plugged) if batt else None,
            "net_up_kbps": round(up_kbps, 1),
            "net_down_kbps": round(down_kbps, 1),
        }

    @staticmethod
    def read_clipboard_text() -> str:
        try:
            import win32clipboard
            import win32con

            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                    return str(data or "")
                return ""
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            return ""

"""Laptop telemetry (CPU, RAM, Disk, Battery) and opt-in clipboard reader."""

from __future__ import annotations

from typing import Any

import psutil


class SystemTools:
    """Provides non-destructive hardware telemetry and opt-in clipboard snapshots."""

    @staticmethod
    def get_telemetry() -> dict[str, Any]:
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        batt = psutil.sensors_battery()
        return {
            "cpu_percent": round(float(cpu), 1),
            "ram_percent": round(float(mem.percent), 1),
            "ram_used_gb": round(mem.used / (1024**3), 1),
            "ram_total_gb": round(mem.total / (1024**3), 1),
            "disk_percent": round(float(disk.percent), 1),
            "battery_percent": int(batt.percent) if batt else None,
            "power_plugged": bool(batt.power_plugged) if batt else None,
        }

    @staticmethod
    def read_clipboard_text() -> str:
        try:
            from PySide6.QtGui import QGuiApplication

            app = QGuiApplication.instance()
            if app is not None:
                cb = app.clipboard()
                if cb is not None:
                    return cb.text() or ""
        except Exception:
            pass
        # Fallback using tkinter if no QGuiApplication is running
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
            text = root.clipboard_get()
            root.destroy()
            return str(text)
        except Exception:
            return ""

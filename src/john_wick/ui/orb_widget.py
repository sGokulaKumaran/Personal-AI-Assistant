"""60 FPS Voice-Reactive Continental Orb & Tactical Reticle Visualizer."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from john_wick.core.schemas import OrbAnimationPreset


class ContinentalOrbWidget(QWidget):
    """Animated reticle & plasma orb driven in real time by mic RMS and TTS RMS."""

    def __init__(self, parent: QWidget | None = None, size: int = 72) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._phase: float = 0.0
        self._mic_rms: float = 0.0
        self._tts_rms: float = 0.0
        self._smoothed_energy: float = 0.0
        self._state: str = "idle_sentinel"
        self._preset: OrbAnimationPreset = OrbAnimationPreset.GOLD_PULSE_CALM

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_pipeline_state(self, state: str) -> None:
        self._state = state
        if state == "lockdown":
            self._preset = OrbAnimationPreset.CRIMSON_ALERT
        elif state in ("idle_sentinel", "stealth_mic_closed") and self._preset == OrbAnimationPreset.CRIMSON_ALERT:
            self._preset = OrbAnimationPreset.GOLD_PULSE_CALM
        self.update()

    def set_preset(self, preset: OrbAnimationPreset) -> None:
        self._preset = preset
        self.update()

    def set_mic_rms(self, rms: float) -> None:
        self._mic_rms = max(0.0, min(1.0, float(rms)))

    def set_tts_rms(self, rms: float) -> None:
        self._tts_rms = max(0.0, min(1.0, float(rms)))

    def _tick(self) -> None:
        speed = 0.045
        if self._state == "thinking":
            speed = 0.11
        elif self._state in ("listening", "speaking"):
            speed = 0.075
        elif self._preset == OrbAnimationPreset.RADAR_SCAN:
            speed = 0.095
        elif self._preset == OrbAnimationPreset.CRIMSON_ALERT:
            speed = 0.13

        self._phase = (self._phase + speed) % (math.tau * 100.0)
        target_energy = max(self._mic_rms, self._tts_rms)
        # Smooth attack / decay envelope
        alpha = 0.38 if target_energy > self._smoothed_energy else 0.18
        self._smoothed_energy += (target_energy - self._smoothed_energy) * alpha
        self.update()

    def _active_colors(self) -> tuple[QColor, QColor, QColor]:
        if self._preset == OrbAnimationPreset.CRIMSON_ALERT or self._state == "lockdown":
            return QColor("#EF4444"), QColor("#991B1B"), QColor("#FCA5A5")
        if self._preset == OrbAnimationPreset.RADAR_SCAN:
            return QColor("#38BDF8"), QColor("#0284C7"), QColor("#D4AF37")
        if self._preset == OrbAnimationPreset.DEEP_SYNTHESIS:
            return QColor("#F5C451"), QColor("#B45309"), QColor("#38BDF8")
        if self._preset == OrbAnimationPreset.CHRONO_ARC:
            return QColor("#10B981"), QColor("#065F46"), QColor("#D4AF37")
        if self._state == "listening":
            return QColor("#E5E7EB"), QColor("#D4AF37"), QColor("#EF4444")
        if self._state == "speaking":
            return QColor("#F5C451"), QColor("#D4AF37"), QColor("#FDE68A")
        if self._state == "thinking":
            return QColor("#D4AF37"), QColor("#78350F"), QColor("#E5E7EB")
        return QColor("#D4AF37"), QColor("#6E581A"), QColor("#9CA3AF")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()
        cx, cy = w / 2.0, h / 2.0
        base_r = min(w, h) * 0.42

        primary, secondary, accent = self._active_colors()
        energy = self._smoothed_energy
        breathe = 0.5 + 0.5 * math.sin(self._phase * 0.9)

        # 1. Outer ambient glow
        glow_r = base_r * (1.06 + energy * 0.24)
        glow = QRadialGradient(QPointF(cx, cy), glow_r)
        c_glow = QColor(primary)
        c_glow.setAlpha(int(40 + energy * 120))
        glow.setColorAt(0.25, c_glow)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

        # 2. Rotating segmented Continental reticle ring
        reticle_r = base_r * (0.94 + energy * 0.08)
        rect = QRectF(cx - reticle_r, cy - reticle_r, reticle_r * 2, reticle_r * 2)
        pen = QPen(primary, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        deg_offset = (self._phase * 28.0) % 360.0
        for idx in range(4):
            start_angle = int((deg_offset + idx * 90) * 16)
            span_angle = int((52 + energy * 20) * 16)
            painter.drawArc(rect, start_angle, span_angle)

        # 3. Inner conic brushed-metal / radar ring
        inner_ring_r = base_r * (0.72 + energy * 0.09)
        conic = QConicalGradient(QPointF(cx, cy), -deg_offset * 1.4)
        c1 = QColor(accent)
        c1.setAlpha(180)
        c2 = QColor(secondary)
        c2.setAlpha(55)
        conic.setColorAt(0.0, c1)
        conic.setColorAt(0.45, c2)
        conic.setColorAt(1.0, c1)
        painter.setPen(QPen(conic, 2.2))
        painter.drawEllipse(QPointF(cx, cy), inner_ring_r, inner_ring_r)

        # 4. Reactive frequency ticks around perimeter (12 tactical nodes)
        tick_pen = QPen(accent, 1.4)
        painter.setPen(tick_pen)
        for i in range(12):
            ang = math.radians(i * 30.0) + self._phase * 0.35
            amp = 2.0 + (energy * 7.5 * (0.55 + 0.45 * math.sin(self._phase * 2.2 + i)))
            r1 = base_r * 0.77
            r2 = r1 + amp
            painter.drawLine(
                QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                QPointF(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2),
            )

        # 5. Central plasma sphere
        core_r = base_r * (0.40 + 0.06 * breathe + energy * 0.22)
        core_grad = QRadialGradient(QPointF(cx - core_r * 0.22, cy - core_r * 0.22), core_r * 1.15)
        bright_core = QColor(primary).lighter(145)
        bright_core.setAlpha(245)
        mid_core = QColor(primary)
        mid_core.setAlpha(210)
        edge_core = QColor(secondary)
        edge_core.setAlpha(185)
        core_grad.setColorAt(0.0, bright_core)
        core_grad.setColorAt(0.55, mid_core)
        core_grad.setColorAt(1.0, edge_core)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(core_grad)
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)

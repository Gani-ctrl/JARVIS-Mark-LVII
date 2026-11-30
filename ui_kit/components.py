"""Reusable PyQt6 HUD components for Mark-LVII-Jarvis."""
from __future__ import annotations

from collections import deque
from PyQt6.QtCore import (
    Qt, QVariantAnimation, QEasingCurve, pyqtSignal, QRectF, QPointF
)
from PyQt6.QtGui import (
    QColor, QPainter, QPainterPath, QPen, QLinearGradient, QFont
)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QFrame
)

from ui_kit.theme import TOKENS, ACCENTS


class GlassCard(QFrame):
    """Dark translucent card with 1px border and optional title row."""

    def __init__(self, title: str = "", accent: str = ACCENTS["cyan"], parent=None):
        super().__init__(parent)
        self._accent = accent
        self.setObjectName("GlassCard")
        self.setStyleSheet(f"""
            QFrame#GlassCard {{
                background-color: {TOKENS['bg_panel']};
                border: 1px solid {TOKENS['border']};
                border-radius: {TOKENS['radius_card']}px;
            }}
            QFrame#GlassCard:hover {{
                border: 1px solid {TOKENS['border_hover']};
            }}
        """)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(12, 12, 12, 12)
        self.root.setSpacing(8)
        if title:
            hdr = QHBoxLayout()
            hdr.setSpacing(8)
            dot = QLabel("▪")
            dot.setStyleSheet(f"color: {accent}; background: transparent; border: none;")
            lbl = QLabel(title.upper())
            lbl.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
            lbl.setStyleSheet(f"color: {TOKENS['text_primary']}; background: transparent; border: none;")
            hdr.addWidget(dot)
            hdr.addWidget(lbl)
            hdr.addStretch()
            self.root.addLayout(hdr)


class GlowButton(QPushButton):
    """Button with primary / ghost / danger variants."""

    def __init__(self, text: str = "", variant: str = "primary", accent: str = ACCENTS["cyan"], parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if variant == "danger":
            fg, bd, bg, hv = TOKENS["danger"], TOKENS["danger"], "rgba(255,77,94,0.14)", "rgba(255,77,94,0.24)"
        elif variant == "ghost":
            fg, bd, bg, hv = TOKENS["text_secondary"], TOKENS["border"], "transparent", "rgba(255,255,255,0.06)"
        else:
            fg, bd, bg, hv = accent, accent, "rgba(0,229,255,0.14)", "rgba(0,229,255,0.24)"
        self.setStyleSheet(f"""
            QPushButton {{
                color: {fg};
                background: {bg};
                border: 1px solid {bd};
                border-radius: {TOKENS['radius_ctrl']}px;
                padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {hv}; }}
            QPushButton:disabled {{ opacity: 0.4; }}
        """)


class PulseDot(QWidget):
    """8px status dot with optional expanding pulse ring."""

    def __init__(self, color: str = TOKENS["text_muted"], reduce_motion: bool = False, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._reduce_motion = reduce_motion
        self._ring = 0.0
        self.setFixedSize(16, 16)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(TOKENS["pulse_ms"])
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_tick)

    def _on_tick(self, val: float) -> None:
        self._ring = float(val)
        self.update()

    def set_state(self, color: str, pulsing: bool = False) -> None:
        self._color = QColor(color)
        if pulsing and not self._reduce_motion:
            if self._anim.state() != QVariantAnimation.State.Running:
                self._anim.start()
        else:
            self._anim.stop()
            self._ring = 0.0
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        if self._ring > 0.0:
            rc = QColor(self._color)
            rc.setAlphaF(max(0.0, 1.0 - self._ring) * 0.55)
            p.setPen(QPen(rc, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 4.0 + self._ring * 4.0
            p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(QPointF(cx, cy), 4.0, 4.0)


class ToggleSwitch(QWidget):
    """38x20 animated toggle switch."""

    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, accent: str = ACCENTS["cyan"], parent=None):
        super().__init__(parent)
        self._checked = checked
        self._accent = QColor(accent)
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(38, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_slide)

    def _on_slide(self, v: float) -> None:
        self._pos = float(v)
        self.update()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool) -> None:
        if self._checked == val:
            return
        self._checked = val
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if val else 0.0)
        self._anim.start()
        self.toggled.emit(val)

    def mousePressEvent(self, event) -> None:
        self.setChecked(not self._checked)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = self._accent if self._checked else QColor(TOKENS["text_muted"])
        track.setAlpha(180 if self._checked else 90)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(0, 0, 38, 20, 10, 10)
        kx = 2 + self._pos * 18
        p.setBrush(QColor(TOKENS["text_primary"]))
        p.drawEllipse(QRectF(kx, 2, 16, 16))


class SparklineWidget(QWidget):
    """60-sample QPainter sparkline with gradient fill."""

    def __init__(self, accent: str = ACCENTS["cyan"], parent=None):
        super().__init__(parent)
        self._samples: deque[float] = deque([0.0] * 30, maxlen=60)
        self._accent = QColor(accent)
        self.setFixedHeight(28)

    def push(self, value: float, color: str | None = None) -> None:
        self._samples.append(max(0.0, min(100.0, float(value))))
        if color:
            self._accent = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:
        if len(self._samples) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pts = list(self._samples)
        step = w / max(1, len(pts) - 1)
        path = QPainterPath()
        for i, v in enumerate(pts):
            x = i * step
            y = h - (v / 100.0) * (h - 4) - 2
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        fill = QPainterPath(path)
        fill.lineTo(w, h)
        fill.lineTo(0, h)
        fill.closeSubpath()
        grad = QLinearGradient(0, 0, 0, h)
        c_top = QColor(self._accent)
        c_top.setAlphaF(0.22)
        c_bot = QColor(self._accent)
        c_bot.setAlphaF(0.0)
        grad.setColorAt(0, c_top)
        grad.setColorAt(1, c_bot)
        p.fillPath(fill, grad)
        p.setPen(QPen(self._accent, 1.5))
        p.drawPath(path)

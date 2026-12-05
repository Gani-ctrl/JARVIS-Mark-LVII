"""Lightweight, crash-safe Hologram Accent Color Picker for Mark-LVII-Jarvis.

Features:
  * Cached 2x-supersampled circular Hue Ring (zero per-frame gradient allocations)
  * 2D Saturation / Brightness (Value) gradient square
  * Precision Saturation & Brightness sliders
  * Synchronized HEX (#RRGGBB) & RGB (0-255) numeric inputs
  * Live color preview (Current vs New + mini hologram ring preview)
  * Preset swatches + Reset to Default (#00D4FF) + Apply / Cancel
"""

from __future__ import annotations

import math
from typing import Callable

from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

UI_FONT = "Segoe UI"
DEFAULT_HOLOGRAM_HEX = "#7770ea"

PRESET_SWATCHES: list[tuple[str, str]] = [
    ("Indigo Violet", "#7770ea"),
    ("Cyan Hologram", "#00d4ff"),
    ("Sky Blue", "#38bdf8"),
    ("Emerald", "#22c55e"),
    ("Amber Glow", "#f59e0b"),
    ("Rose", "#f43f5e"),
    ("Electric Purple", "#a855f7"),
    ("Ice White", "#f4f5f7"),
]


def normalize_hex(value: str, fallback: str = DEFAULT_HOLOGRAM_HEX) -> str:
    """Validate and normalize a #RRGGBB string safely."""
    raw = (value or "").strip().lower()
    if not raw.startswith("#"):
        raw = "#" + raw
    if len(raw) == 7:
        try:
            int(raw[1:], 16)
            return raw
        except ValueError:
            pass
    return fallback


class HueRingWidget(QWidget):
    """Cached circular hue wheel with smooth drag interaction."""

    hue_changed = pyqtSignal(float)  # [0.0, 1.0)

    _RING_W = 18

    def __init__(self, hue: float = 0.53, sat: float = 1.0, val: float = 1.0, parent=None):
        super().__init__(parent)
        self.setFixedSize(164, 164)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hue = max(0.0, min(0.9999, float(hue)))
        self._sat = max(0.0, min(1.0, float(sat)))
        self._val = max(0.0, min(1.0, float(val)))
        self._dragging = False
        self._ring_cache: QPixmap | None = None

    def set_hsv(self, hue: float, sat: float, val: float) -> None:
        self._hue = max(0.0, min(0.9999, float(hue)))
        self._sat = max(0.0, min(1.0, float(sat)))
        self._val = max(0.0, min(1.0, float(val)))
        self.update()

    def _ring_rect(self) -> QRectF:
        m = self._RING_W / 2.0 + 4.0
        return QRectF(self.rect()).adjusted(m, m, -m, -m)

    def _ensure_ring_cache(self) -> QPixmap:
        if self._ring_cache is not None and not self._ring_cache.isNull():
            return self._ring_cache
        dpr = 2
        w, h = self.width() * dpr, self.height() * dpr
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(
            (self._RING_W / 2.0 + 4.0) * dpr,
            (self._RING_W / 2.0 + 4.0) * dpr,
            (self.width() - self._RING_W - 8.0) * dpr,
            (self.height() - self._RING_W - 8.0) * dpr,
        )
        grad = QConicalGradient(rect.center(), 0)
        for deg in range(0, 361, 15):
            grad.setColorAt(deg / 360.0, QColor.fromHsvF((deg % 360) / 360.0, 1.0, 1.0))
        p.setPen(QPen(QBrush(grad), self._RING_W * dpr))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)
        p.end()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(dpr)
        self._ring_cache = pm
        return pm

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self._ensure_ring_cache())

        rect = self._ring_rect()
        center = rect.center()

        # Inner live hologram preview disc
        preview = QColor.fromHsvF(self._hue, self._sat, self._val)
        inner = rect.adjusted(26, 26, -26, -26)
        p.setPen(QPen(QColor("#383E49"), 1.5))
        p.setBrush(QBrush(preview))
        p.drawEllipse(inner)

        # Draggable hue handle
        rad = rect.width() / 2.0
        ang = self._hue * 2.0 * math.pi
        hx = center.x() + rad * math.cos(ang)
        hy = center.y() - rad * math.sin(ang)
        p.setPen(QPen(QColor("#17191F"), 2.0))
        p.setBrush(QBrush(QColor("#F4F5F7")))
        p.drawEllipse(QPointF(hx, hy), 7.0, 7.0)
        p.end()

    def _pick_at(self, pos: QPointF) -> None:
        c = QRectF(self.rect()).center()
        dx = pos.x() - c.x()
        dy = c.y() - pos.y()
        ang = math.atan2(dy, dx)
        hue = (ang / (2.0 * math.pi)) % 1.0
        self._hue = min(0.9999, max(0.0, hue))
        self.update()
        self.hue_changed.emit(self._hue)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pick_at(e.position())

    def mouseMoveEvent(self, e) -> None:
        if self._dragging:
            self._pick_at(e.position())

    def mouseReleaseEvent(self, _e) -> None:
        self._dragging = False


class SVSquareWidget(QWidget):
    """2D Saturation (X) x Brightness/Value (Y) picker canvas."""

    sv_changed = pyqtSignal(float, float)

    def __init__(self, hue: float = 0.53, sat: float = 1.0, val: float = 1.0, parent=None):
        super().__init__(parent)
        self.setFixedSize(164, 164)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._hue = max(0.0, min(0.9999, float(hue)))
        self._sat = max(0.0, min(1.0, float(sat)))
        self._val = max(0.0, min(1.0, float(val)))
        self._dragging = False

    def set_hsv(self, hue: float, sat: float, val: float) -> None:
        self._hue = max(0.0, min(0.9999, float(hue)))
        self._sat = max(0.0, min(1.0, float(sat)))
        self._val = max(0.0, min(1.0, float(val)))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)

        pure = QColor.fromHsvF(self._hue, 1.0, 1.0)
        g_h = QLinearGradient(r.left(), 0, r.right(), 0)
        g_h.setColorAt(0.0, QColor("#FFFFFF"))
        g_h.setColorAt(1.0, pure)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g_h))
        p.drawRoundedRect(r, 8, 8)

        g_v = QLinearGradient(0, r.top(), 0, r.bottom())
        g_v.setColorAt(0.0, QColor(0, 0, 0, 0))
        g_v.setColorAt(1.0, QColor(0, 0, 0, 255))
        p.setBrush(QBrush(g_v))
        p.drawRoundedRect(r, 8, 8)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#383E49"), 1.2))
        p.drawRoundedRect(r, 8, 8)

        px = r.left() + self._sat * r.width()
        py = r.top() + (1.0 - self._val) * r.height()
        p.setPen(QPen(QColor("#17191F"), 2.0))
        p.setBrush(QBrush(QColor("#FFFFFF")))
        p.drawEllipse(QPointF(px, py), 6.0, 6.0)
        p.end()

    def _pick_at(self, pos: QPointF) -> None:
        w = max(1.0, float(self.width() - 2))
        h = max(1.0, float(self.height() - 2))
        sat = max(0.0, min(1.0, (pos.x() - 1.0) / w))
        val = max(0.0, min(1.0, 1.0 - (pos.y() - 1.0) / h))
        self._sat = sat
        self._val = val
        self.update()
        self.sv_changed.emit(sat, val)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pick_at(e.position())

    def mouseMoveEvent(self, e) -> None:
        if self._dragging:
            self._pick_at(e.position())

    def mouseReleaseEvent(self, _e) -> None:
        self._dragging = False


class HologramColorDialog(QDialog):
    """Modern Untitled-UI dark modal dialog for customizing JARVIS Hologram Accent."""

    color_applied = pyqtSignal(str)

    def __init__(
        self,
        initial_hex: str = DEFAULT_HOLOGRAM_HEX,
        on_preview: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Hologram Accent Color")
        self.setModal(True)
        self.setFixedSize(460, 560)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._initial_hex = normalize_hex(initial_hex, DEFAULT_HOLOGRAM_HEX)
        self._current_hex = self._initial_hex
        self._on_preview = on_preview
        self._syncing = False

        c0 = QColor(self._initial_hex)
        self._h = max(0.0, c0.hsvHueF() if c0.hsvHueF() >= 0 else 0.53)
        self._s = max(0.0, c0.hsvSaturationF())
        self._v = max(0.0, c0.valueF())

        self.setStyleSheet(f"""
            QDialog {{
                background: #1D2028;
                color: #F4F5F7;
                font-family: '{UI_FONT}';
            }}
            QLabel {{
                color: #F4F5F7;
                background: transparent;
            }}
            QLineEdit, QSpinBox {{
                background: #1A1D24;
                color: #F4F5F7;
                border: 1px solid #383E49;
                border-radius: 7px;
                padding: 5px 8px;
                font-family: '{UI_FONT}';
                font-size: 12px;
            }}
            QLineEdit:focus, QSpinBox:focus {{
                border: 1px solid #7770EA;
            }}
            QSlider::groove:horizontal {{
                background: #292E38;
                height: 6px;
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: #F4F5F7;
                border: 2px solid #7770EA;
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 8px;
            }}
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(14)

        hdr = QLabel("Hologram Accent Color")
        hdr.setFont(QFont(UI_FONT, 14, QFont.Weight.Bold))
        sub = QLabel("Customize the 3D JARVIS hologram glow and accent color.")
        sub.setFont(QFont(UI_FONT, 9))
        sub.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(hdr)
        lay.addWidget(sub)

        # Pickers row: Hue Ring + 2D Saturation/Brightness Square
        pick_row = QHBoxLayout()
        pick_row.setSpacing(18)
        self._ring = HueRingWidget(self._h, self._s, self._v)
        self._sv_sq = SVSquareWidget(self._h, self._s, self._v)
        self._ring.hue_changed.connect(self._on_ring_hue)
        self._sv_sq.sv_changed.connect(self._on_sq_sv)
        pick_row.addStretch()
        pick_row.addWidget(self._ring)
        pick_row.addWidget(self._sv_sq)
        pick_row.addStretch()
        lay.addLayout(pick_row)

        # Saturation & Brightness sliders
        def _slider_row(lbl_txt: str, initial_pct: int, cb) -> tuple[QSlider, QLabel]:
            r = QHBoxLayout()
            r.setSpacing(10)
            l = QLabel(lbl_txt)
            l.setFixedWidth(74)
            l.setFont(QFont(UI_FONT, 9, QFont.Weight.DemiBold))
            l.setStyleSheet("color: #B0B7C4;")
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            sl.setValue(initial_pct)
            sl.valueChanged.connect(cb)
            vl = QLabel(f"{initial_pct}%")
            vl.setFixedWidth(38)
            vl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            vl.setStyleSheet("color: #858E9C;")
            r.addWidget(l)
            r.addWidget(sl, stretch=1)
            r.addWidget(vl)
            lay.addLayout(r)
            return sl, vl

        self._sat_sl, self._sat_val_lbl = _slider_row(
            "Saturation", int(round(self._s * 100)), self._on_slider_sv
        )
        self._val_sl, self._val_val_lbl = _slider_row(
            "Brightness", int(round(self._v * 100)), self._on_slider_sv
        )

        # HEX + RGB + Live Preview row
        vals_frame = QFrame()
        vals_frame.setStyleSheet(
            "background: #222630; border: 1px solid #383E49; border-radius: 10px;"
        )
        vf_lay = QHBoxLayout(vals_frame)
        vf_lay.setContentsMargins(12, 10, 12, 10)
        vf_lay.setSpacing(10)

        self._swatch_cur = QFrame()
        self._swatch_cur.setFixedSize(26, 36)
        self._swatch_cur.setToolTip(f"Previous: {self._initial_hex}")
        self._swatch_cur.setStyleSheet(
            f"background: {self._initial_hex}; border: 1px solid #4A5262; border-radius: 6px;"
        )
        self._swatch_new = QFrame()
        self._swatch_new.setFixedSize(36, 36)
        self._swatch_new.setToolTip("Live preview")
        vf_lay.addWidget(self._swatch_cur)
        vf_lay.addWidget(self._swatch_new)

        hex_col = QVBoxLayout()
        hex_col.setSpacing(2)
        hl = QLabel("HEX")
        hl.setFont(QFont(UI_FONT, 7, QFont.Weight.Bold))
        hl.setStyleSheet("color: #858E9C; border: none;")
        self._hex_in = QLineEdit(self._current_hex.upper())
        self._hex_in.setFixedWidth(90)
        self._hex_in.setMaxLength(7)
        self._hex_in.textEdited.connect(self._on_hex_edited)
        hex_col.addWidget(hl)
        hex_col.addWidget(self._hex_in)
        vf_lay.addLayout(hex_col)

        self._rgb_spins: list[QSpinBox] = []
        for ch_lbl in ("R", "G", "B"):
            cc = QVBoxLayout()
            cc.setSpacing(2)
            cl = QLabel(ch_lbl)
            cl.setFont(QFont(UI_FONT, 7, QFont.Weight.Bold))
            cl.setStyleSheet("color: #858E9C; border: none;")
            sp = QSpinBox()
            sp.setRange(0, 255)
            sp.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            sp.setFixedWidth(52)
            sp.valueChanged.connect(self._on_rgb_edited)
            cc.addWidget(cl)
            cc.addWidget(sp)
            vf_lay.addLayout(cc)
            self._rgb_spins.append(sp)

        lay.addWidget(vals_frame)

        # Presets row
        pres_hdr = QLabel("Presets")
        pres_hdr.setFont(QFont(UI_FONT, 9, QFont.Weight.DemiBold))
        pres_hdr.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(pres_hdr)

        pres_row = QHBoxLayout()
        pres_row.setSpacing(8)
        for p_name, p_hex in PRESET_SWATCHES:
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setToolTip(f"{p_name} ({p_hex})")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: {p_hex}; border: 2px solid #383E49; border-radius: 14px; }}"
                "QPushButton:hover { border-color: #FFFFFF; }"
            )
            b.clicked.connect(lambda _=False, hx=p_hex: self.set_hex(hx))
            pres_row.addWidget(b)
        pres_row.addStretch()
        lay.addLayout(pres_row)

        lay.addStretch()

        # Footer buttons: Reset to Default | Cancel | Apply
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        reset_btn = QPushButton("Reset to Default")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet(
            "QPushButton { background: #292E38; color: #F4F5F7; border: 1px solid #383E49; "
            "border-radius: 8px; padding: 8px 13px; font-size: 12px; font-weight: 500; }"
            "QPushButton:hover { background: #333946; }"
        )
        reset_btn.clicked.connect(self._reset_default)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(reset_btn.styleSheet())
        cancel_btn.clicked.connect(self.reject)

        apply_btn = QPushButton("Apply")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.setDefault(True)
        apply_btn.setStyleSheet(
            "QPushButton { background: #7770EA; color: #FFFFFF; border: none; "
            "border-radius: 8px; padding: 8px 18px; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { background: #8A84F2; }"
        )
        apply_btn.clicked.connect(self._apply)

        btn_row.addWidget(reset_btn)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(apply_btn)
        lay.addLayout(btn_row)

        self._sync_ui_from_hsv(emit_preview=False)

    def selected_hex(self) -> str:
        return self._current_hex

    def set_hex(self, hex_str: str) -> None:
        hx = normalize_hex(hex_str, self._current_hex)
        c = QColor(hx)
        if c.hsvHueF() >= 0:
            self._h = c.hsvHueF()
        self._s = c.hsvSaturationF()
        self._v = c.valueF()
        self._sync_ui_from_hsv(emit_preview=True)

    def _on_ring_hue(self, hue: float) -> None:
        if self._syncing:
            return
        self._h = hue
        self._sync_ui_from_hsv(emit_preview=True)

    def _on_sq_sv(self, sat: float, val: float) -> None:
        if self._syncing:
            return
        self._s = sat
        self._v = val
        self._sync_ui_from_hsv(emit_preview=True)

    def _on_slider_sv(self, _val: int) -> None:
        if self._syncing:
            return
        self._s = self._sat_sl.value() / 100.0
        self._v = self._val_sl.value() / 100.0
        self._sync_ui_from_hsv(emit_preview=True)

    def _on_hex_edited(self, text: str) -> None:
        if self._syncing:
            return
        t = (text or "").strip().lower()
        if t.startswith("#") and len(t) == 7:
            try:
                int(t[1:], 16)
            except ValueError:
                return
            self.set_hex(t)

    def _on_rgb_edited(self, _val: int) -> None:
        if self._syncing:
            return
        r, g, b = (sp.value() for sp in self._rgb_spins)
        c = QColor(r, g, b)
        if c.hsvHueF() >= 0:
            self._h = c.hsvHueF()
        self._s = c.hsvSaturationF()
        self._v = c.valueF()
        self._sync_ui_from_hsv(emit_preview=True)

    def _sync_ui_from_hsv(self, *, emit_preview: bool) -> None:
        self._syncing = True
        try:
            c = QColor.fromHsvF(self._h, self._s, self._v)
            self._current_hex = c.name().lower()
            self._ring.set_hsv(self._h, self._s, self._v)
            self._sv_sq.set_hsv(self._h, self._s, self._v)

            spct = int(round(self._s * 100))
            vpct = int(round(self._v * 100))
            self._sat_sl.setValue(spct)
            self._val_sl.setValue(vpct)
            self._sat_val_lbl.setText(f"{spct}%")
            self._val_val_lbl.setText(f"{vpct}%")

            if self._hex_in.text().lower() != self._current_hex:
                self._hex_in.setText(self._current_hex.upper())

            rgb = (c.red(), c.green(), c.blue())
            for sp, v in zip(self._rgb_spins, rgb):
                if sp.value() != v:
                    sp.setValue(v)

            self._swatch_new.setStyleSheet(
                f"background: {self._current_hex}; border: 1px solid #7770EA; border-radius: 6px;"
            )
        finally:
            self._syncing = False

        if emit_preview and self._on_preview:
            try:
                self._on_preview(self._current_hex)
            except Exception:
                pass

    def _reset_default(self) -> None:
        self.set_hex(DEFAULT_HOLOGRAM_HEX)

    def _apply(self) -> None:
        self.color_applied.emit(self._current_hex)
        self.accept()

    def reject(self) -> None:
        if self._on_preview and self._current_hex != self._initial_hex:
            try:
                self._on_preview(self._initial_hex)
            except Exception:
                pass
        super().reject()

"""Modern Untitled-UI-inspired shell components for Mark-LVII-Jarvis.

Provides:
- ModernToggle: sleek pill switch painted cleanly with QPainter
- NavRail: 56px slim primary left icon navigation rail
- SettingsWorkspace: secondary sidebar + searchable settings & integrations pages
- SystemMonitorPage: clean dark telemetry overview
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import Qt, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from memory import config_manager

UI_FONT = "Segoe UI"
MONO_FONT = "Consolas"

M = {
    "bg_app": "#0c0e12",
    "bg_sidebar": "#111318",
    "bg_card": "#161920",
    "bg_input": "#12151b",
    "bg_hover": "#1b1f28",
    "bg_active": "#212632",
    "border": "#222630",
    "border_strong": "#303644",
    "text_primary": "#f1f5f9",
    "text_secondary": "#94a3b8",
    "text_muted": "#64748b",
    "accent": "#22b8cf",
    "accent_soft": "rgba(34, 184, 207, 0.14)",
    "indigo": "#5b6cf9",
    "ok": "#10b981",
    "warn": "#f59e0b",
    "danger": "#ef4444",
}


class ModernToggle(QCheckBox):
    """Minimal pill toggle switch matching Untitled UI."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 22)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        track_col = QColor(M["indigo"] if self.isChecked() else "#2a303d")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(track_col))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)

        r = h - 6
        x = (w - r - 3) if self.isChecked() else 3
        p.setBrush(QBrush(QColor("#ffffff")))
        p.drawEllipse(QRectF(x, 3, r, r))
        p.end()


def _divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {M['border']}; border: none;")
    return line


def _input_style() -> str:
    return f"""
        QLineEdit, QComboBox, QTextEdit {{
            background: {M['bg_input']};
            color: {M['text_primary']};
            border: 1px solid {M['border_strong']};
            border-radius: 8px;
            padding: 7px 11px;
            font-family: '{UI_FONT}';
            font-size: 13px;
        }}
        QLineEdit:focus, QComboBox:focus, QTextEdit:focus {{
            border: 1px solid {M['accent']};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}
        QComboBox QAbstractItemView {{
            background: {M['bg_card']};
            color: {M['text_primary']};
            border: 1px solid {M['border_strong']};
            selection-background-color: {M['bg_active']};
        }}
    """


def _btn_primary() -> str:
    return f"""
        QPushButton {{
            background: {M['accent']};
            color: #061014;
            border: none;
            border-radius: 8px;
            padding: 7px 14px;
            font-family: '{UI_FONT}';
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton:hover {{ background: #3bc9db; }}
        QPushButton:disabled {{ background: #26323d; color: #64748b; }}
    """


def _btn_secondary() -> str:
    return f"""
        QPushButton {{
            background: {M['bg_card']};
            color: {M['text_primary']};
            border: 1px solid {M['border_strong']};
            border-radius: 8px;
            padding: 7px 14px;
            font-family: '{UI_FONT}';
            font-size: 12px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background: {M['bg_hover']}; border-color: #424a5c; }}
    """


class NavRail(QWidget):
    """Slim 56px primary icon navigation rail."""

    navigate = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(56)
        self.setStyleSheet(
            f"background: {M['bg_sidebar']}; border-right: 1px solid {M['border']};"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(6)

        brand = QPushButton("J")
        brand.setFixedSize(38, 38)
        brand.setCursor(Qt.CursorShape.PointingHandCursor)
        brand.setToolTip("JARVIS Dashboard")
        brand.setFont(QFont(UI_FONT, 13, QFont.Weight.Bold))
        brand.setStyleSheet(f"""
            QPushButton {{
                background: {M['bg_card']};
                color: {M['accent']};
                border: 1px solid {M['border_strong']};
                border-radius: 10px;
            }}
            QPushButton:hover {{ border-color: {M['accent']}; }}
        """)
        brand.clicked.connect(lambda: self.navigate.emit("dashboard"))
        lay.addWidget(brand, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(8)

        self._btns: dict[str, QPushButton] = {}
        items = [
            ("dashboard", "⌂", "Dashboard"),
            ("controls", "🎙", "Voice & Quick Controls"),
            ("monitor", "◔", "System Monitor"),
            ("integrations", "⊞", "Integrations & Plugins"),
            ("memory", "≡", "Memory & Context"),
            ("settings", "⚙", "Settings"),
        ]
        for key, icon, tip in items:
            btn = QPushButton(icon)
            btn.setCheckable(True)
            btn.setFixedSize(38, 38)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.setFont(QFont(UI_FONT, 13))
            btn.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            self._btns[key] = btn
            lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

        lay.addStretch()

        plus_bot = QPushButton("+")
        plus_bot.setFixedSize(28, 28)
        plus_bot.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_bot.setToolTip("Quick Action — Integrations")
        plus_bot.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {M['text_secondary']}; "
            f"border: 1px solid {M['border_strong']}; border-radius: 6px; font-size: 13px; }}"
            f"QPushButton:hover {{ color: {M['text_primary']}; background: {M['bg_hover']}; }}"
        )
        plus_bot.clicked.connect(lambda: self.navigate.emit("integrations"))
        lay.addWidget(plus_bot, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(8)

        # Subtle bottom status dots (matching Untitled UI reference)
        for col, tip in (
            ("#a78bfa", "Core Online"),
            (M["indigo"], "3D HUD Active"),
            (M["ok"], "Plugins Ready"),
        ):
            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot.setToolTip(tip)
            dot.setStyleSheet(
                f"background: {col}; border-radius: 4px; border: none;"
            )
            lay.addWidget(dot, alignment=Qt.AlignmentFlag.AlignCenter)
            lay.addSpacing(4)

        self.set_active("dashboard")

    def set_active(self, key: str) -> None:
        for k, btn in self._btns.items():
            active = k == key
            btn.setChecked(active)
            if active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {M['bg_active']};
                        color: {M['text_primary']};
                        border: 1px solid {M['border_strong']};
                        border-radius: 8px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent;
                        color: {M['text_secondary']};
                        border: none;
                        border-radius: 8px;
                    }}
                    QPushButton:hover {{
                        background: {M['bg_hover']};
                        color: {M['text_primary']};
                    }}
                """)


class _ThemePreviewCard(QFrame):
    """Selectable visual theme preview card with miniature UI wireframe & check badge."""

    clicked = pyqtSignal(str)

    def __init__(
        self,
        key: str,
        title: str,
        bg_top: str,
        accent: str,
        selected: bool = False,
        mode: str = "theme",
        parent=None,
    ):
        super().__init__(parent)
        self._key = key
        self._selected = selected
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(196, 134)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._frame = QFrame()
        self._frame.setFixedSize(196, 106)
        p_lay = QVBoxLayout(self._frame)
        p_lay.setContentsMargins(8, 7, 8, 8)
        p_lay.setSpacing(6)

        # Window chrome dots + checkmark badge
        top_row = QHBoxLayout()
        top_row.setSpacing(4)
        for dc in ("#ef4444", "#f59e0b", "#10b981"):
            d = QLabel()
            d.setFixedSize(6, 6)
            d.setStyleSheet(f"background: {dc}; border-radius: 3px; border: none;")
            top_row.addWidget(d)
        top_row.addSpacing(6)
        mini_ttl = QLabel("Your dashboard" if mode == "theme" else "Telemetry & HUD")
        mini_ttl.setFont(QFont(UI_FONT, 7))
        mini_ttl.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        top_row.addWidget(mini_ttl)
        top_row.addStretch()
        self._check = QLabel("✓")
        self._check.setFixedSize(18, 18)
        self._check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check.setFont(QFont(UI_FONT, 9, QFont.Weight.Bold))
        self._check.setStyleSheet(
            f"background: {M['indigo']}; color: #fff; border-radius: 9px; border: none;"
        )
        top_row.addWidget(self._check)
        p_lay.addLayout(top_row)

        # Miniature wireframe body (sidebar + content bars or rows)
        mini_body = QHBoxLayout()
        mini_body.setSpacing(6)
        mini_side = QFrame()
        mini_side.setFixedWidth(36)
        mini_side.setStyleSheet(
            f"background: {M['bg_sidebar']}; border: 1px solid {M['border']}; border-radius: 4px;"
        )
        mini_body.addWidget(mini_side)

        mini_main = QFrame()
        mini_main.setStyleSheet(
            f"background: {bg_top}; border: 1px solid {M['border']}; border-radius: 4px;"
        )
        mm_lay = QVBoxLayout(mini_main)
        mm_lay.setContentsMargins(6, 6, 6, 6)
        mm_lay.setSpacing(4)
        if mode == "theme":
            hdr_bar = QFrame()
            hdr_bar.setFixedHeight(8)
            hdr_bar.setStyleSheet(f"background: {accent}; border-radius: 3px; border: none;")
            b1 = QFrame()
            b1.setFixedHeight(14)
            b1.setStyleSheet(f"background: {M['bg_active']}; border-radius: 3px; border: none;")
            b2 = QFrame()
            b2.setFixedHeight(14)
            b2.setStyleSheet(f"background: {M['bg_hover']}; border-radius: 3px; border: none;")
            mm_lay.addWidget(hdr_bar)
            mm_lay.addWidget(b1)
            mm_lay.addWidget(b2)
        else:
            for r_i in range(4):
                row_b = QFrame()
                row_b.setFixedHeight(7 if key == "compact" else 10)
                row_b.setStyleSheet(
                    f"background: {accent if r_i == 0 else M['bg_active']}; border-radius: 2px; border: none;"
                )
                mm_lay.addWidget(row_b)
        mm_lay.addStretch()
        mini_body.addWidget(mini_main, stretch=1)
        p_lay.addLayout(mini_body, stretch=1)

        lay.addWidget(self._frame)

        lbl = QLabel(title)
        lbl.setFont(QFont(UI_FONT, 10, QFont.Weight.Medium))
        lbl.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        lay.addWidget(lbl)

        self.setStyleSheet("background: transparent; border: none;")
        self.set_selected(selected)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._check.setVisible(selected)
        bd = M["indigo"] if selected else M["border_strong"]
        bw = "2px" if selected else "1px"
        self._frame.setStyleSheet(
            f"QFrame {{ background: {M['bg_card']}; border: {bw} solid {bd}; border-radius: 10px; }}"
        )

    def mousePressEvent(self, _event) -> None:
        self.clicked.emit(self._key)


class SystemMonitorPage(QWidget):
    """Dedicated clean System Monitor workspace page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 26)
        lay.setSpacing(18)

        hdr = QLabel("System Monitor")
        hdr.setFont(QFont(UI_FONT, 18, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub = QLabel("Real-time hardware utilization, thermal telemetry, and runtime status.")
        sub.setFont(QFont(UI_FONT, 10))
        sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        lay.addWidget(hdr)
        lay.addWidget(sub)
        lay.addWidget(_divider())

        self._cards: dict[str, tuple[QLabel, QLabel]] = {}
        grid_row1 = QHBoxLayout()
        grid_row1.setSpacing(14)
        for key, title, hint in (
            ("cpu", "CPU Usage", "Processor load"),
            ("mem", "Memory (RAM)", "System memory"),
            ("gpu", "GPU Load", "Graphics core"),
        ):
            card, val_lbl, sub_lbl = self._make_card(title, hint)
            self._cards[key] = (val_lbl, sub_lbl)
            grid_row1.addWidget(card)
        lay.addLayout(grid_row1)

        grid_row2 = QHBoxLayout()
        grid_row2.setSpacing(14)
        for key, title, hint in (
            ("net", "Network Throughput", "Live I/O rate"),
            ("tmp", "Temperature", "Sensor readout"),
            ("up", "Session & System", "Uptime & processes"),
        ):
            card, val_lbl, sub_lbl = self._make_card(title, hint)
            self._cards[key] = (val_lbl, sub_lbl)
            grid_row2.addWidget(card)
        lay.addLayout(grid_row2)
        lay.addStretch()

    def _make_card(self, title: str, hint: str) -> tuple[QFrame, QLabel, QLabel]:
        f = QFrame()
        f.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border']}; border-radius: 10px;"
        )
        l = QVBoxLayout(f)
        l.setContentsMargins(16, 14, 16, 14)
        l.setSpacing(6)
        t = QLabel(title)
        t.setFont(QFont(UI_FONT, 10, QFont.Weight.DemiBold))
        t.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
        v = QLabel("--")
        v.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
        v.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        s = QLabel(hint)
        s.setFont(QFont(UI_FONT, 9))
        s.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        l.addWidget(t)
        l.addWidget(v)
        l.addWidget(s)
        return f, v, s

    def update_metrics(self, cpu: str, mem: str, net: str, gpu: str, tmp: str, up: str, proc: str) -> None:
        self._cards["cpu"][0].setText(cpu)
        self._cards["mem"][0].setText(mem)
        self._cards["net"][0].setText(net)
        self._cards["gpu"][0].setText(gpu)
        self._cards["tmp"][0].setText(tmp)
        self._cards["up"][0].setText(up)
        self._cards["up"][1].setText(proc)


class SettingsWorkspace(QWidget):
    """Untitled-UI-inspired Settings & Integrations workspace."""

    back_requested = pyqtSignal()

    _CATEGORIES = [
        ("appearance", "✦", "Appearance"),
        ("engine", "🔌", "AI Engine & Models"),
        ("audio", "🎧", "Audio & Microphone"),
        ("integrations", "⊞", "Integrations & Plugins"),
        ("memory", "🧠", "Memory & Context"),
        ("remote", "◉", "Remote & System"),
        ("assistant", "🤖", "Assistant Preferences"),
    ]

    def __init__(self, callbacks: dict[str, Callable[..., Any]], parent=None):
        super().__init__(parent)
        self._cb = callbacks
        self.setStyleSheet(f"background: {M['bg_app']}; {_input_style()}")

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Secondary Sidebar (232px) ───────────────────────────────────────
        side = QWidget()
        side.setFixedWidth(232)
        side.setStyleSheet(
            f"background: {M['bg_sidebar']}; border-right: 1px solid {M['border']};"
        )
        s_lay = QVBoxLayout(side)
        s_lay.setContentsMargins(14, 16, 14, 14)
        s_lay.setSpacing(10)

        # Identity header
        id_row = QHBoxLayout()
        badge = QLabel("J")
        badge.setFixedSize(30, 30)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFont(QFont(UI_FONT, 11, QFont.Weight.Bold))
        badge.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #22b8cf, stop:1 #5b6cf9);"
            f"color: #fff; border-radius: 8px; border: none;"
        )
        id_col = QVBoxLayout()
        id_col.setSpacing(1)
        id_title = QLabel("JARVIS")
        id_title.setFont(QFont(UI_FONT, 10, QFont.Weight.Bold))
        id_title.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        id_sub = QLabel("Mark LVII · Desktop")
        id_sub.setFont(QFont(UI_FONT, 8))
        id_sub.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        id_col.addWidget(id_title)
        id_col.addWidget(id_sub)
        id_row.addWidget(badge)
        id_row.addLayout(id_col)
        id_row.addStretch()
        s_lay.addLayout(id_row)

        lbl_settings = QLabel("Settings")
        lbl_settings.setFont(QFont(UI_FONT, 11, QFont.Weight.DemiBold))
        lbl_settings.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        s_lay.addWidget(lbl_settings)

        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍  Search")
        self._search.textChanged.connect(self._filter_nav)
        s_lay.addWidget(self._search)

        self._nav_btns: dict[str, QPushButton] = {}
        self._stack = QStackedWidget()
        for idx, (key, icon, title) in enumerate(self._CATEGORIES):
            btn = QPushButton(f"{icon}   {title.replace('&', '&&')}")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(36)
            btn.setFont(QFont(UI_FONT, 10))
            btn.clicked.connect(lambda _=False, k=key, i=idx: self._select(k, i))
            self._nav_btns[key] = btn
            s_lay.addWidget(btn)

        s_lay.addStretch()

        back_btn = QPushButton("←  Back to Dashboard")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setStyleSheet(_btn_secondary())
        back_btn.clicked.connect(self.back_requested.emit)
        s_lay.addWidget(back_btn)

        root.addWidget(side)

        # ── Main Content Scroll Area ────────────────────────────────────────
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(f"background: {M['bg_app']}; border: none;")
        self._scroll.setWidget(self._stack)
        root.addWidget(self._scroll, stretch=1)

        self._build_pages()
        self._select("appearance", 0)

    def select_category(self, key: str) -> None:
        for idx, (k, _, _) in enumerate(self._CATEGORIES):
            if k == key:
                self._select(k, idx)
                break

    def _select(self, key: str, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        for k, btn in self._nav_btns.items():
            active = k == key
            btn.setChecked(active)
            if active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {M['bg_active']}; color: {M['text_primary']};
                        border: none; border-radius: 8px; text-align: left; padding: 0 10px;
                        font-weight: 600;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; color: {M['text_secondary']};
                        border: none; border-radius: 8px; text-align: left; padding: 0 10px;
                    }}
                    QPushButton:hover {{ background: {M['bg_hover']}; color: {M['text_primary']}; }}
                """)

    def _filter_nav(self, text: str) -> None:
        q = text.strip().lower()
        for key, _, title in self._CATEGORIES:
            self._nav_btns[key].setVisible((not q) or (q in title.lower()))

    def _page_shell(self, title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout, QLabel]:
        page = QWidget()
        page.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(36, 28, 36, 32)
        lay.setSpacing(18)

        hdr = QLabel(title)
        hdr.setFont(QFont(UI_FONT, 18, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub = QLabel(subtitle)
        sub.setFont(QFont(UI_FONT, 10))
        sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        status = QLabel("")
        status.setFont(QFont(UI_FONT, 10))
        status.setStyleSheet(f"color: {M['ok']}; background: transparent;")

        lay.addWidget(hdr)
        lay.addWidget(sub)
        lay.addWidget(_divider())
        return page, lay, status

    def _row(self, parent_lay: QVBoxLayout, label: str, desc: str, ctrl: QWidget) -> None:
        row = QHBoxLayout()
        row.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(2)
        l = QLabel(label)
        l.setFont(QFont(UI_FONT, 10, QFont.Weight.DemiBold))
        l.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        d = QLabel(desc)
        d.setFont(QFont(UI_FONT, 9))
        d.setWordWrap(True)
        d.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        left.addWidget(l)
        left.addWidget(d)
        left_w = QWidget()
        left_w.setFixedWidth(260)
        left_w.setLayout(left)
        row.addWidget(left_w)
        row.addWidget(ctrl, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        parent_lay.addLayout(row)
        parent_lay.addWidget(_divider())

    def _build_pages(self) -> None:
        self._stack.addWidget(self._page_appearance())
        self._stack.addWidget(self._page_engine())
        self._stack.addWidget(self._page_audio())
        self._stack.addWidget(self._page_integrations())
        self._stack.addWidget(self._page_memory())
        self._stack.addWidget(self._page_remote())
        self._stack.addWidget(self._page_assistant())

    # ── 1. Appearance ───────────────────────────────────────────────────────
    def _page_appearance(self) -> QWidget:
        page, lay, status = self._page_shell(
            "Appearance settings",
            "",
        )

        # Appearance sub-header + divider (Untitled UI exact layout)
        sub_hdr = QLabel("Appearance")
        sub_hdr.setFont(QFont(UI_FONT, 12, QFont.Weight.DemiBold))
        sub_hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub_desc = QLabel("Change how JARVIS looks and feels on your desktop.")
        sub_desc.setFont(QFont(UI_FONT, 10))
        sub_desc.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        lay.addWidget(sub_hdr)
        lay.addWidget(sub_desc)
        lay.addWidget(_divider())

        # Interface theme cards
        cards_wrap = QWidget()
        cw_lay = QHBoxLayout(cards_wrap)
        cw_lay.setContentsMargins(0, 0, 0, 0)
        cw_lay.setSpacing(14)
        cur_style = config_manager.get_hud_style()
        self._card_face = _ThemePreviewCard("face", "3D Hologram Face", "#0b111a", M["accent"], cur_style == "face", mode="theme")
        self._card_core = _ThemePreviewCard("core", "Reactor Core", "#0b111a", M["indigo"], cur_style != "face", mode="theme")

        def _pick_hud(k: str):
            config_manager.save_hud_style(k)
            self._card_face.set_selected(k == "face")
            self._card_core.set_selected(k != "face")
            if self._cb.get("set_hud_style"):
                self._cb["set_hud_style"](k)
            status.setText(f"Centerpiece set to {k}.")

        self._card_face.clicked.connect(_pick_hud)
        self._card_core.clicked.connect(_pick_hud)
        cw_lay.addWidget(self._card_face)
        cw_lay.addWidget(self._card_core)
        cw_lay.addStretch()
        self._row(lay, "Interface theme", "Select or customize your JARVIS centerpiece mode.", cards_wrap)

        # Transparent / Brief toggle
        brief_tg = ModernToggle(config_manager.get_brief_enabled())
        brief_tg.toggled.connect(lambda v: (
            config_manager.save_brief_enabled(v),
            status.setText(f"Compact brief responses {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Compact responses", "Keep spoken and HUD output concise by default.", brief_tg)

        # Accent color selector dropdown + swatches
        acc_wrap = QWidget()
        al = QHBoxLayout(acc_wrap)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(8)
        acc_cb = QComboBox()
        acc_cb.addItems(["●  Cyan Hologram", "●  Sky Blue", "●  Emerald", "●  Amber Glow"])
        acc_cb.setFixedSize(210, 34)
        acc_cb.setStyleSheet(_input_style())
        acc_map = {0: "#00d4ff", 1: "#38bdf8", 2: "#10b981", 3: "#f59e0b"}
        acc_cb.currentIndexChanged.connect(lambda idx: (
            self._cb["apply_accent"](acc_map[idx]) if self._cb.get("apply_accent") else None,
            status.setText("Accent palette updated."),
        ))
        al.addWidget(acc_cb)
        custom_btn = QPushButton("Hue Wheel…")
        custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        custom_btn.setStyleSheet(_btn_secondary())
        custom_btn.clicked.connect(lambda: self._cb["open_customize"]() if self._cb.get("open_customize") else None)
        al.addWidget(custom_btn)
        al.addStretch()
        self._row(lay, "Accent color", "Choose the primary accent applied across the HUD.", acc_wrap)

        # Layout density preview cards (Default vs Compact, matching Tables view in reference)
        dens_wrap = QWidget()
        dw_lay = QHBoxLayout(dens_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(14)
        self._dens_def = _ThemePreviewCard("default", "Default", "#0f1218", M["indigo"], True, mode="density")
        self._dens_cmp = _ThemePreviewCard("compact", "Compact", "#0f1218", M["accent"], False, mode="density")

        def _pick_dens(k: str):
            self._dens_def.set_selected(k == "default")
            self._dens_cmp.set_selected(k == "compact")
            status.setText(f"Workspace density set to {k}.")

        self._dens_def.clicked.connect(_pick_dens)
        self._dens_cmp.clicked.connect(_pick_dens)
        dw_lay.addWidget(self._dens_def)
        dw_lay.addWidget(self._dens_cmp)
        dw_lay.addStretch()
        self._row(lay, "Workspace view", "How telemetry and activity panels are spaced in the app.", dens_wrap)

        # Fullscreen toggle
        fs_btn = QPushButton("Toggle Fullscreen  [F11]")
        fs_btn.setStyleSheet(_btn_secondary())
        fs_btn.setFixedWidth(200)
        fs_btn.clicked.connect(lambda: self._cb["toggle_fullscreen"]() if self._cb.get("toggle_fullscreen") else None)
        self._row(lay, "Window Mode", "Switch between windowed desktop and fullscreen HUD.", fs_btn)

        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 2. AI Engine & Models ───────────────────────────────────────────────
    def _page_engine(self) -> QWidget:
        page, lay, status = self._page_shell(
            "AI Engine & Models",
            "Configure Gemini cloud API or local Ollama / OpenAI-compatible inference.",
        )

        mode_cb = QComboBox()
        mode_cb.addItems(["gemini", "custom"])
        mode_cb.setCurrentText(config_manager.get_provider_mode() or "gemini")
        mode_cb.setFixedWidth(260)
        self._row(lay, "Provider Mode", "Use 'gemini' for Google Cloud or 'custom' for local Ollama.", mode_cb)

        # Masked Gemini API key + show/hide toggle
        key_wrap = QWidget()
        kl = QHBoxLayout(key_wrap)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        key_in = QLineEdit(config_manager.get_gemini_key() or "")
        key_in.setEchoMode(QLineEdit.EchoMode.Password)
        key_in.setPlaceholderText("AIza...")
        eye_btn = QPushButton("Show")
        eye_btn.setFixedWidth(64)
        eye_btn.setStyleSheet(_btn_secondary())

        def _toggle_eye():
            masked = key_in.echoMode() == QLineEdit.EchoMode.Password
            key_in.setEchoMode(QLineEdit.EchoMode.Normal if masked else QLineEdit.EchoMode.Password)
            eye_btn.setText("Hide" if masked else "Show")

        eye_btn.clicked.connect(_toggle_eye)
        kl.addWidget(key_in)
        kl.addWidget(eye_btn)
        self._row(lay, "Gemini API Key", "Stored locally in config/api_keys.json; masked by default.", key_wrap)

        # Ollama / Custom config
        ollama_cfg = config_manager.get_provider_config("ollama") or {}
        url_in = QLineEdit(ollama_cfg.get("base_url") or "http://127.0.0.1:11434/v1")
        self._row(lay, "Local / Ollama Base URL", "OpenAI-compatible endpoint for offline local models.", url_in)

        model_in = QLineEdit(ollama_cfg.get("model") or "qwen3:8b")
        self._row(lay, "Local Model Name", "Model tag served by Ollama or your local server.", model_in)

        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(10)
        save_btn = QPushButton("Save Engine Settings")
        save_btn.setStyleSheet(_btn_primary())

        def _save_engine():
            config_manager.save_provider_mode(mode_cb.currentText())
            if key_in.text().strip():
                config_manager.save_api_keys(key_in.text().strip())
            config_manager.save_provider_config(
                "ollama", {"base_url": url_in.text().strip(), "model": model_in.text().strip()}
            )
            status.setText("AI engine configuration saved.")

        save_btn.clicked.connect(_save_engine)
        adv_btn = QPushButton("Open Full Providers Panel…")
        adv_btn.setStyleSheet(_btn_secondary())
        adv_btn.clicked.connect(lambda: self._cb["open_providers"]() if self._cb.get("open_providers") else None)
        al.addWidget(save_btn)
        al.addWidget(adv_btn)
        al.addStretch()
        lay.addWidget(actions)
        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 3. Audio & Microphone ───────────────────────────────────────────────
    def _page_audio(self) -> QWidget:
        page, lay, status = self._page_shell(
            "Audio & Microphone",
            "Manage voice wake word, push-to-talk, brief responses, and audio devices.",
        )

        wake_tg = ModernToggle(config_manager.get_wake_word_enabled())
        wake_tg.toggled.connect(lambda v: (
            self._cb["toggle_wake"](v) if self._cb.get("toggle_wake") else config_manager.save_wake_word_enabled(v),
            status.setText(f"Wake word {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Wake Word", "Listen for 'Hey Jarvis' hands-free activation.", wake_tg)

        ptt_tg = ModernToggle(config_manager.get_push_to_talk_enabled())
        ptt_tg.toggled.connect(lambda v: (
            self._cb["toggle_ptt"](v) if self._cb.get("toggle_ptt") else config_manager.save_push_to_talk_enabled(v),
            status.setText(f"Push-to-talk {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Push-to-Talk", "Hold hotkey to speak instead of continuous listening.", ptt_tg)

        brief_tg = ModernToggle(config_manager.get_brief_enabled())
        brief_tg.toggled.connect(lambda v: (
            config_manager.save_brief_enabled(v),
            status.setText(f"Brief replies {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Brief Spoken Replies", "Keep spoken responses short and to the point.", brief_tg)

        dev_btn = QPushButton("Configure Input / Output Devices…")
        dev_btn.setStyleSheet(_btn_secondary())
        dev_btn.setFixedWidth(250)
        dev_btn.clicked.connect(lambda: self._cb["open_audio"]() if self._cb.get("open_audio") else None)
        self._row(lay, "Audio Hardware", "Select microphone and speaker output devices.", dev_btn)

        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 4. Integrations & Plugins ───────────────────────────────────────────
    def _page_integrations(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(36, 28, 36, 32)
        lay.setSpacing(18)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(14)
        hdr_icon = QLabel("⊞")
        hdr_icon.setFixedSize(44, 44)
        hdr_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr_icon.setFont(QFont(UI_FONT, 16))
        hdr_icon.setStyleSheet(
            f"background: {M['bg_card']}; color: {M['text_primary']}; "
            f"border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        hdr = QLabel("Integrations")
        hdr.setFont(QFont(UI_FONT, 18, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub = QLabel("Boost your workflow with connected Google Workspace and JARVIS plugins.")
        sub.setFont(QFont(UI_FONT, 10))
        sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        hdr_col.addWidget(hdr)
        hdr_col.addWidget(sub)
        hdr_row.addWidget(hdr_icon)
        hdr_row.addLayout(hdr_col)
        hdr_row.addStretch()
        lay.addLayout(hdr_row)
        lay.addWidget(_divider())

        status = QLabel("")
        status.setFont(QFont(UI_FONT, 10))
        status.setStyleSheet(f"color: {M['ok']}; background: transparent;")

        # Segmented filter bar (All apps | Connected | Disconnected)
        seg = QFrame()
        seg.setStyleSheet(
            f"background: {M['bg_sidebar']}; border: 1px solid {M['border']}; border-radius: 8px;"
        )
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(4)
        filter_btns: dict[str, QPushButton] = {}
        cards_meta: list[tuple[QFrame, bool]] = []

        def _apply_filter(mode: str):
            for k, b in filter_btns.items():
                act = k == mode
                b.setStyleSheet(
                    f"QPushButton {{ background: {M['bg_active'] if act else 'transparent'}; "
                    f"color: {M['text_primary'] if act else M['text_secondary']}; "
                    f"border: none; border-radius: 6px; padding: 5px 12px; font-weight: {'600' if act else '500'}; }}"
                )
            for card, is_conn in cards_meta:
                if mode == "all":
                    card.setVisible(True)
                elif mode == "connected":
                    card.setVisible(is_conn)
                else:
                    card.setVisible(not is_conn)

        for fk, fl in (("all", "All apps"), ("connected", "Connected"), ("disconnected", "Disconnected")):
            fb = QPushButton(fl)
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.clicked.connect(lambda _=False, m=fk: _apply_filter(m))
            filter_btns[fk] = fb
            seg_lay.addWidget(fb)
        seg_wrap = QHBoxLayout()
        seg_wrap.addWidget(seg)
        seg_wrap.addStretch()
        lay.addLayout(seg_wrap)

        from core import drive_sync
        drive_st = drive_sync.status()
        drive_conn = bool(drive_st["connected"])

        # Collapsible Google Drive configuration panel (toggled by Drive card's ⚙)
        drive_drawer = QFrame()
        drive_drawer.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        drive_drawer.hide()
        dl = QVBoxLayout(drive_drawer)
        dl.setContentsMargins(18, 16, 18, 16)
        dl.setSpacing(10)
        d_hdr = QLabel("Google Drive Configuration")
        d_hdr.setFont(QFont(UI_FONT, 11, QFont.Weight.Bold))
        d_hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        dl.addWidget(d_hdr)

        cfg = config_manager.get_plugin_config("google_drive")
        folders_in = QTextEdit()
        folders_in.setFixedHeight(62)
        folders_in.setPlaceholderText("Paste Google Drive folder links or IDs (one per line)")
        raw_f = cfg.get("folder_ids") or []
        folders_in.setPlainText("\n".join(raw_f) if isinstance(raw_f, list) else str(raw_f))
        dl.addWidget(QLabel("Scoped Folder Links / IDs"))
        dl.addWidget(folders_in)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(12)
        hour_in = QLineEdit(str(cfg.get("sync_hour") or "08:00"))
        hour_in.setFixedWidth(96)
        mb_in = QLineEdit(str(cfg.get("max_file_mb") or 20))
        mb_in.setFixedWidth(76)
        sum_tg = ModernToggle(bool(cfg.get("summarise", True)))
        opt_row.addWidget(QLabel("Daily Sync:"))
        opt_row.addWidget(hour_in)
        opt_row.addWidget(QLabel("Max MB:"))
        opt_row.addWidget(mb_in)
        opt_row.addWidget(QLabel("Summarise:"))
        opt_row.addWidget(sum_tg)
        opt_row.addStretch()
        dl.addLayout(opt_row)

        d_btns = QHBoxLayout()
        save_d = QPushButton("Save Config")
        save_d.setStyleSheet(_btn_secondary())
        conn_d = QPushButton("Connect Drive")
        conn_d.setStyleSheet(_btn_primary())
        sync_d = QPushButton("Sync Now")
        sync_d.setStyleSheet(_btn_secondary())

        def _save_drive():
            try:
                mb_val = float(mb_in.text().strip() or "20")
            except ValueError:
                status.setText("Max MB must be a number.")
                return
            ids = drive_sync.parse_folder_ids(folders_in.toPlainText())
            config_manager.save_plugin_config("google_drive", {
                "folder_ids": ids,
                "sync_hour": hour_in.text().strip() or "08:00",
                "max_file_mb": mb_val,
                "summarise": sum_tg.isChecked(),
            })
            status.setText(f"Google Drive config saved ({len(ids)} folder(s)).")

        def _connect_drive():
            _save_drive()
            status.setText("Opening browser for Google Drive read-only consent…")
            threading.Thread(target=lambda: print(drive_sync.connect()), daemon=True).start()

        def _sync_drive():
            _save_drive()
            status.setText("Syncing Google Drive in background…")
            def _bg():
                try:
                    res = drive_sync.sync()
                    print("Drive sync complete:", res.get("counts"))
                except Exception as exc:
                    print("Drive sync error:", exc)
            threading.Thread(target=_bg, daemon=True).start()

        save_d.clicked.connect(_save_drive)
        conn_d.clicked.connect(_connect_drive)
        sync_d.clicked.connect(_sync_drive)
        d_btns.addWidget(save_d)
        d_btns.addWidget(conn_d)
        d_btns.addWidget(sync_d)
        d_btns.addStretch()
        dl.addLayout(d_btns)

        def _make_integration_card(
            pid: str, name: str, domain: str, desc: str,
            icon_txt: str, icon_bg: str, connected: bool, on_gear: Callable[[], None] | None = None
        ) -> QFrame:
            card = QFrame()
            card.setStyleSheet(
                f"background: {M['bg_card']}; border: 1px solid {M['border']}; border-radius: 10px;"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 15, 16, 15)
            cl.setSpacing(10)

            top = QHBoxLayout()
            top.setSpacing(10)
            ic = QLabel(icon_txt)
            ic.setFixedSize(36, 36)
            ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ic.setFont(QFont(UI_FONT, 14))
            ic.setStyleSheet(f"background: {icon_bg}; color: #fff; border-radius: 8px; border: none;")
            meta = QVBoxLayout()
            meta.setSpacing(1)
            nl = QLabel(name)
            nl.setFont(QFont(UI_FONT, 11, QFont.Weight.Bold))
            nl.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
            dm = QLabel(domain)
            dm.setFont(QFont(UI_FONT, 8))
            dm.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
            meta.addWidget(nl)
            meta.addWidget(dm)

            tg = ModernToggle(config_manager.get_plugin_enabled(pid))
            tg.toggled.connect(lambda v, p_id=pid, p_n=name: (
                config_manager.save_plugin_enabled(p_id, v),
                status.setText(f"{p_n} {'enabled' if v else 'disabled'}."),
            ))
            top.addWidget(ic)
            top.addLayout(meta)
            top.addStretch()
            top.addWidget(tg)
            cl.addLayout(top)

            dl_txt = QLabel(desc)
            dl_txt.setFont(QFont(UI_FONT, 9))
            dl_txt.setWordWrap(True)
            dl_txt.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
            cl.addWidget(dl_txt)

            foot = QHBoxLayout()
            foot.setSpacing(8)
            if connected:
                c_btn = QPushButton("✓  Connected")
                c_btn.setStyleSheet(_btn_secondary())
            else:
                c_btn = QPushButton("+  Connect")
                c_btn.setStyleSheet(_btn_secondary())
            if on_gear:
                c_btn.clicked.connect(on_gear)
            else:
                c_btn.clicked.connect(lambda: self._cb["open_plugin_settings"]() if self._cb.get("open_plugin_settings") else None)
            foot.addWidget(c_btn)

            if on_gear:
                gear = QPushButton("⚙")
                gear.setFixedSize(32, 32)
                gear.setCursor(Qt.CursorShape.PointingHandCursor)
                gear.setStyleSheet(
                    f"QPushButton {{ background: {M['bg_card']}; color: {M['text_primary']}; "
                    f"border: 1px solid {M['border_strong']}; border-radius: 8px; padding: 0px; font-size: 13px; }}"
                    f"QPushButton:hover {{ background: {M['bg_hover']}; }}"
                )
                gear.clicked.connect(on_gear)
                foot.addWidget(gear)
            foot.addStretch()
            cl.addLayout(foot)
            cards_meta.append((card, connected))
            return card

        # 2-column card grid matching squareui.com reference
        integrations_spec = [
            ("google_drive", "Google Drive", "drive.google.com",
             "Sync folders daily, read PDFs/Docs/Sheets, and answer questions via local RAG.",
             "📁", "#0ea5e9", drive_conn, lambda: drive_drawer.setVisible(not drive_drawer.isVisible())),
            ("gmail", "Gmail", "mail.google.com",
             "Read unread inbox threads, summarize emails, and draft replies on demand.",
             "✉", "#ef4444", config_manager.get_plugin_enabled("gmail"), None),
            ("calendar", "Google Calendar", "calendar.google.com",
             "Inspect upcoming schedule, create events, and coordinate daily reminders.",
             "📅", "#3b82f6", config_manager.get_plugin_enabled("calendar"), None),
            ("whatsapp", "WhatsApp", "web.whatsapp.com",
             "Send messages and check conversations hands-free through JARVIS.",
             "💬", "#10b981", config_manager.get_plugin_enabled("whatsapp"), None),
        ]

        for i in range(0, len(integrations_spec), 2):
            row = QHBoxLayout()
            row.setSpacing(12)
            for item in integrations_spec[i:i + 2]:
                row.addWidget(_make_integration_card(*item))
            lay.addLayout(row)

        lay.addWidget(drive_drawer)

        # Plugin Manager / Schemas triggers
        mgr_row = QHBoxLayout()
        pm_btn = QPushButton("Manage All Plugins…")
        pm_btn.setStyleSheet(_btn_secondary())
        pm_btn.clicked.connect(lambda: self._cb["open_plugins"]() if self._cb.get("open_plugins") else None)
        ps_btn = QPushButton("All Plugin Schemas…")
        ps_btn.setStyleSheet(_btn_secondary())
        ps_btn.clicked.connect(lambda: self._cb["open_plugin_settings"]() if self._cb.get("open_plugin_settings") else None)
        mgr_row.addWidget(pm_btn)
        mgr_row.addWidget(ps_btn)
        mgr_row.addStretch()
        lay.addLayout(mgr_row)
        lay.addWidget(status)
        lay.addStretch()

        _apply_filter("all")
        return page

    # ── 5. Memory & Context ─────────────────────────────────────────────────
    def _page_memory(self) -> QWidget:
        page, lay, status = self._page_shell(
            "Memory & Context",
            "Inspect persistent user facts, RAG document folders, and session memory.",
        )
        open_btn = QPushButton("Open Memory & Knowledge Manager…")
        open_btn.setStyleSheet(_btn_primary())
        open_btn.setFixedWidth(260)
        open_btn.clicked.connect(lambda: self._cb["open_memory"]() if self._cb.get("open_memory") else None)
        self._row(lay, "Persistent Memory", "View, edit, or clear stored facts and indexed folders.", open_btn)
        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 6. Remote & System ──────────────────────────────────────────────────
    def _page_remote(self) -> QWidget:
        page, lay, status = self._page_shell(
            "Remote & System",
            "Companion phone dashboard access, desktop shortcut, and startup behavior.",
        )
        rem_btn = QPushButton("Open Remote Control QR & Key…")
        rem_btn.setStyleSheet(_btn_primary())
        rem_btn.setFixedWidth(240)
        rem_btn.clicked.connect(lambda: self._cb["open_remote"]() if self._cb.get("open_remote") else None)
        self._row(lay, "Remote Control", "Connect your phone or tablet over the local dashboard.", rem_btn)

        sc_btn = QPushButton("Create / Refresh Desktop Shortcut")
        sc_btn.setStyleSheet(_btn_secondary())
        sc_btn.setFixedWidth(240)
        sc_btn.clicked.connect(lambda: (
            self._cb["create_shortcut"]() if self._cb.get("create_shortcut") else None,
            status.setText("Desktop shortcut updated."),
        ))
        self._row(lay, "Desktop Shortcut", "Install or repair the Jarvis.lnk launcher on your Desktop.", sc_btn)

        auto_btn = QPushButton("Toggle Auto-Start on Login")
        auto_btn.setStyleSheet(_btn_secondary())
        auto_btn.setFixedWidth(240)
        auto_btn.clicked.connect(lambda: self._cb["toggle_autostart"]() if self._cb.get("toggle_autostart") else None)
        self._row(lay, "Auto-Start", "Launch JARVIS automatically when you sign in.", auto_btn)

        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 7. Assistant Preferences ────────────────────────────────────────────
    def _page_assistant(self) -> QWidget:
        page, lay, status = self._page_shell(
            "Assistant Preferences",
            "Identity, voice selection, and conversational behavior.",
        )

        name_in = QLineEdit(config_manager.get_assistant_name())
        name_in.setFixedWidth(260)
        self._row(lay, "Assistant Name", "Name displayed in the HUD header and spoken responses.", name_in)

        user_in = QLineEdit(config_manager.get_user_name())
        user_in.setFixedWidth(260)
        self._row(lay, "Your Name", "How JARVIS addresses you.", user_in)

        voice_cb = QComboBox()
        voice_cb.addItems(["Kore", "Puck", "Charon", "Fenrir", "Aoede"])
        voice_cb.setCurrentText(config_manager.get_voice())
        voice_cb.setFixedWidth(260)
        self._row(lay, "Voice Profile", "Gemini Live voice used for spoken output.", voice_cb)

        think_tg = ModernToggle(config_manager.get_thinking_enabled())
        think_tg.toggled.connect(lambda v: config_manager.save_thinking_enabled(v))
        self._row(lay, "Extended Thinking", "Allow deeper reasoning before answering complex queries.", think_tg)

        pro_tg = ModernToggle(config_manager.get_proactive_audio_enabled())
        pro_tg.toggled.connect(lambda v: config_manager.save_proactive_audio_enabled(v))
        self._row(lay, "Proactive Audio", "Allow JARVIS to chime in when relevant context appears.", pro_tg)

        save_btn = QPushButton("Save Assistant Preferences")
        save_btn.setStyleSheet(_btn_primary())
        save_btn.setFixedWidth(220)

        def _save_asst():
            config_manager.save_assistant_config(name_in.text().strip() or "JARVIS", user_in.text().strip() or "Sir")
            config_manager.save_voice(voice_cb.currentText())
            if self._cb.get("voice_change"):
                self._cb["voice_change"]()
            status.setText("Assistant preferences saved.")

        save_btn.clicked.connect(_save_asst)
        lay.addWidget(save_btn)
        lay.addWidget(status)
        lay.addStretch()
        return page

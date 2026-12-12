"""Untitled-UI-faithful refined dark shell components for Mark-LVII-Jarvis.

Uses refined charcoal-slate surfaces (#17191F / #1D2028 / #222630 / #292E38),
#383E49 hairline borders, #7770EA accent controls, Segoe UI typography, and
crisp Lucide SVG outline + official vector brand icons (zero emojis).
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PyQt6.QtCore import Qt, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import integrations
from gui.icons import brand_pixmap, svg_icon, svg_pixmap
from memory import config_manager

UI_FONT = "Segoe UI"

M = {
    "bg_app": "#17191F",
    "bg_rail": "#191C24",
    "bg_sidebar": "#1D2028",
    "bg_card": "#222630",
    "bg_elevated": "#292E38",
    "bg_input": "#1A1D24",
    "bg_hover": "#2D3340",
    "bg_active": "#292E38",
    "selected": "#383E49",
    "border": "#303642",
    "border_strong": "#383E49",
    "border_hover": "#4A5262",
    "text_primary": "#F4F5F7",
    "text_secondary": "#B0B7C4",
    "text_muted": "#858E9C",
    "accent": "#7770EA",
    "accent_hover": "#8A84F2",
    "accent_dim": "#5B54C9",
    "holo_cyan": "#00D4FF",
    "ok": "#22C55E",
    "warn": "#F59E0B",
    "danger": "#EF4444",
}


class ModernToggle(QCheckBox):
    """Minimal pill toggle switch matching Untitled UI (#7770EA active)."""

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
        track_col = QColor(M["accent"] if self.isChecked() else M["selected"])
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
            selection-background-color: {M['bg_elevated']};
        }}
    """


def _btn_primary() -> str:
    return f"""
        QPushButton {{
            background: {M['accent']};
            color: #ffffff;
            border: none;
            border-radius: 8px;
            padding: 7px 14px;
            font-family: '{UI_FONT}';
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton:hover {{ background: {M['accent_hover']}; }}
        QPushButton:disabled {{ background: {M['bg_elevated']}; color: {M['text_muted']}; }}
    """


def _btn_secondary() -> str:
    return f"""
        QPushButton {{
            background: {M['bg_elevated']};
            color: {M['text_primary']};
            border: 1px solid {M['border_strong']};
            border-radius: 8px;
            padding: 7px 13px;
            font-family: '{UI_FONT}';
            font-size: 12px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background: {M['bg_hover']}; border-color: {M['border_hover']}; }}
        QPushButton:disabled {{ background: {M['bg_card']}; color: {M['text_muted']}; border-color: {M['border']}; }}
    """


def _btn_compact_secondary() -> str:
    return f"""
        QPushButton {{
            background: {M['bg_elevated']};
            color: {M['text_primary']};
            border: 1px solid {M['border_strong']};
            border-radius: 7px;
            padding: 6px 10px;
            font-family: '{UI_FONT}';
            font-size: 11px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background: {M['bg_hover']}; border-color: {M['border_hover']}; }}
        QPushButton:disabled {{ background: {M['bg_card']}; color: {M['text_muted']}; border-color: {M['border']}; }}
    """


def _btn_compact_primary() -> str:
    return f"""
        QPushButton {{
            background: {M['accent']};
            color: #ffffff;
            border: none;
            border-radius: 7px;
            padding: 6px 11px;
            font-family: '{UI_FONT}';
            font-size: 11px;
            font-weight: 600;
        }}
        QPushButton:hover {{ background: {M['accent_hover']}; }}
        QPushButton:disabled {{ background: {M['bg_elevated']}; color: {M['text_muted']}; }}
    """


def _btn_compact_danger() -> str:
    return f"""
        QPushButton {{
            background: rgba(239, 68, 68, 0.14);
            color: #FCA5A5;
            border: 1px solid rgba(239, 68, 68, 0.35);
            border-radius: 7px;
            padding: 6px 10px;
            font-family: '{UI_FONT}';
            font-size: 11px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background: rgba(239, 68, 68, 0.24); border-color: #EF4444; }}
    """


def _btn_danger() -> str:
    return f"""
        QPushButton {{
            background: rgba(239, 68, 68, 0.14);
            color: #FCA5A5;
            border: 1px solid rgba(239, 68, 68, 0.35);
            border-radius: 8px;
            padding: 7px 13px;
            font-family: '{UI_FONT}';
            font-size: 12px;
            font-weight: 500;
        }}
        QPushButton:hover {{ background: rgba(239, 68, 68, 0.24); border-color: #EF4444; }}
    """


class NavRail(QWidget):
    """Slim 56px primary icon navigation rail with Lucide SVG outline icons."""

    navigate = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(56)
        self.setStyleSheet(
            f"background: {M['bg_rail']}; border-right: 1px solid {M['border']};"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 14, 9, 14)
        lay.setSpacing(6)

        plus_top = QPushButton()
        plus_top.setIcon(svg_icon("plus", M["text_secondary"], 16))
        plus_top.setIconSize(QSize(16, 16))
        plus_top.setFixedSize(36, 36)
        plus_top.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_top.setToolTip("Return to Dashboard")
        plus_top.setStyleSheet(f"""
            QPushButton {{
                background: {M['bg_card']};
                border: 1px solid {M['border_strong']};
                border-radius: 8px;
            }}
            QPushButton:hover {{ background: {M['bg_hover']}; border-color: {M['border_hover']}; }}
        """)
        plus_top.clicked.connect(lambda: self.navigate.emit("dashboard"))
        lay.addWidget(plus_top, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(8)

        self._btns: dict[str, tuple[QPushButton, str]] = {}
        items = [
            ("dashboard", "home", "Dashboard"),
            ("appearance", "palette", "Appearance"),
            ("controls", "sliders", "Voice & Quick Controls"),
            ("memory", "database", "Memory & Context"),
            ("monitor", "bar-chart-2", "System Monitor"),
            ("integrations", "layers", "Integrations & Plugins"),
            ("settings", "settings", "Settings"),
        ]
        for key, icon_name, tip in items:
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setFixedSize(36, 36)
            btn.setIconSize(QSize(18, 18))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            self._btns[key] = (btn, icon_name)
            lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

        lay.addStretch()

        help_bot = QPushButton()
        help_bot.setIcon(svg_icon("help-circle", M["text_secondary"], 16))
        help_bot.setIconSize(QSize(16, 16))
        help_bot.setFixedSize(34, 34)
        help_bot.setCursor(Qt.CursorShape.PointingHandCursor)
        help_bot.setToolTip("What Can I Do?")
        help_bot.setStyleSheet(
            f"QPushButton {{ background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {M['bg_hover']}; }}"
        )
        help_bot.clicked.connect(lambda: self.navigate.emit("capabilities"))
        self._btns["capabilities"] = (help_bot, "help-circle")
        lay.addWidget(help_bot, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(10)

        for col, tip in (
            ("#A78BFA", "Core Active"),
            (M["accent"], "3D HUD Ready"),
            (M["ok"], "Telemetry Live"),
        ):
            dot = QLabel()
            dot.setFixedSize(7, 7)
            dot.setToolTip(tip)
            dot.setStyleSheet(f"background: {col}; border-radius: 3px; border: none;")
            lay.addWidget(dot, alignment=Qt.AlignmentFlag.AlignCenter)
            lay.addSpacing(5)

        self.set_active("dashboard")

    def set_active(self, key: str) -> None:
        for k, (btn, icon_name) in self._btns.items():
            active = k == key
            btn.setChecked(active)
            btn.setIcon(svg_icon(icon_name, M["text_primary"] if active else M["text_secondary"], 18))
            if active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {M['bg_elevated']};
                        border: 1px solid {M['border_hover']};
                        border-radius: 8px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent;
                        border: none;
                        border-radius: 8px;
                    }}
                    QPushButton:hover {{ background: {M['bg_hover']}; }}
                """)


class _ThemePreviewCard(QFrame):
    """Selectable visual theme preview card matching Untitled UI's miniature previews."""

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
        self.setFixedSize(202, 136)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._frame = QFrame()
        self._frame.setFixedSize(202, 108)
        p_lay = QVBoxLayout(self._frame)
        p_lay.setContentsMargins(9, 7, 9, 8)
        p_lay.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(4)
        for dc in ("#EF4444", "#F59E0B", "#22C55E"):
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

        self._check = QLabel()
        self._check.setFixedSize(18, 18)
        self._check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check.setPixmap(svg_pixmap("check", "#ffffff", 11))
        self._check.setStyleSheet(
            f"background: {M['accent']}; border-radius: 9px; border: none;"
        )
        top_row.addWidget(self._check)
        p_lay.addLayout(top_row)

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
            b1.setStyleSheet(f"background: {M['bg_elevated']}; border-radius: 3px; border: none;")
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
                    f"background: {accent if r_i == 0 else M['bg_elevated']}; border-radius: 2px; border: none;"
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
        bd = M["accent"] if selected else M["border_strong"]
        bw = "2px" if selected else "1px"
        self._frame.setStyleSheet(
            f"QFrame {{ background: {M['bg_card']}; border: {bw} solid {bd}; border-radius: 10px; }}"
        )

    def mousePressEvent(self, _event) -> None:
        self.clicked.emit(self._key)


class SystemMonitorPage(QWidget):
    """Dedicated clean System Monitor workspace page backed by real measured metrics."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(18)

        hdr = QLabel("System Monitor")
        hdr.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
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
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        l = QVBoxLayout(f)
        l.setContentsMargins(18, 16, 18, 16)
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


class CapabilitiesPage(QWidget):
    """'What Can I Do?' Windows capabilities & quick-prompt showcase."""

    back_requested = pyqtSignal()

    def __init__(self, on_try_prompt: Callable[[str], None] | None = None, parent=None):
        super().__init__(parent)
        self._on_try = on_try_prompt
        self.setStyleSheet(f"background: {M['bg_app']};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(f"background: {M['bg_app']}; border: none;")

        body = QWidget()
        body.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(40, 32, 40, 36)
        lay.setSpacing(18)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(14)
        h_ico = QLabel()
        h_ico.setFixedSize(42, 42)
        h_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_ico.setPixmap(svg_pixmap("help-circle", M["text_primary"], 20))
        h_ico.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        hdr = QLabel("What Can I Do?")
        hdr.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub = QLabel("Real Windows automation, Google Workspace, and local tools — click any prompt to run.")
        sub.setFont(QFont(UI_FONT, 10))
        sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        h_col.addWidget(hdr)
        h_col.addWidget(sub)
        hdr_row.addWidget(h_ico)
        hdr_row.addLayout(h_col)
        hdr_row.addStretch()

        back_btn = QPushButton("  Back to Dashboard")
        back_btn.setIcon(svg_icon("arrow-left", M["text_secondary"], 14))
        back_btn.setStyleSheet(_btn_secondary())
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(self.back_requested.emit)
        hdr_row.addWidget(back_btn)
        lay.addLayout(hdr_row)
        lay.addWidget(_divider())

        sections = [
            (
                "cpu",
                "Windows Desktop & System Control",
                "Launch apps, adjust volume/brightness/Wi-Fi, manage files, and inspect hardware telemetry.",
                [
                    "Open Notepad and VS Code",
                    "Check my CPU, RAM, and disk usage",
                    "Increase volume to 60%",
                ],
            ),
            (
                "layers",
                "Google Drive, Gmail & Calendar",
                "Sync Drive folders, summarize real Gmail threads, and inspect upcoming calendar schedules.",
                [
                    "Sync my Google Drive",
                    "Summarize my unread emails in Gmail",
                    "What is on my Google Calendar this week?",
                ],
            ),
            (
                "search",
                "Web Search, Browser & Media",
                "Automate browser workflows, search the live web, check weather, or play YouTube in the HUD.",
                [
                    "Search the web for latest Python release",
                    "What is the weather today?",
                    "Play relaxing lofi music on YouTube",
                ],
            ),
            (
                "database",
                "Documents, Local RAG & Coding",
                "Extract text from PDFs, Word, Excel, PowerPoint, and search indexed folders privately.",
                [
                    "Search my indexed Drive notes",
                    "Summarize the uploaded file",
                    "Help me debug a Python script",
                ],
            ),
            (
                "mic",
                "Live Voice, Vision & Gestures",
                "Switch speaking voices live, inspect your screen or webcam feed, and control with gestures.",
                [
                    "Change your voice to another profile",
                    "Look at my screen and explain this error",
                    "Set a reminder for 6 PM",
                ],
            ),
            (
                "message-circle",
                "WhatsApp Cloud API & Routines",
                "Send verified WhatsApp Cloud messages, manage reminders, and run background tasks.",
                [
                    "Check my WhatsApp integration status",
                    "List my scheduled reminders",
                    "Remember my preferred coding style",
                ],
            ),
        ]

        for i in range(0, len(sections), 2):
            row = QHBoxLayout()
            row.setSpacing(14)
            for icon_name, title, desc, prompts in sections[i:i + 2]:
                card = QFrame()
                card.setStyleSheet(
                    f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(18, 16, 18, 16)
                cl.setSpacing(10)

                top = QHBoxLayout()
                top.setSpacing(10)
                ic = QLabel()
                ic.setFixedSize(32, 32)
                ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
                ic.setPixmap(svg_pixmap(icon_name, M["text_primary"], 16))
                ic.setStyleSheet(
                    f"background: {M['bg_elevated']}; border: 1px solid {M['border_strong']}; border-radius: 8px;"
                )
                tl = QLabel(title)
                tl.setFont(QFont(UI_FONT, 11, QFont.Weight.DemiBold))
                tl.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
                top.addWidget(ic)
                top.addWidget(tl)
                top.addStretch()
                cl.addLayout(top)

                dl = QLabel(desc)
                dl.setFont(QFont(UI_FONT, 9))
                dl.setWordWrap(True)
                dl.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
                cl.addWidget(dl)

                for pr in prompts:
                    pb = QPushButton(f"  {pr}")
                    pb.setIcon(svg_icon("send", M["accent"], 12))
                    pb.setCursor(Qt.CursorShape.PointingHandCursor)
                    pb.setStyleSheet(
                        f"QPushButton {{ background: {M['bg_sidebar']}; color: {M['text_primary']}; "
                        f"border: 1px solid {M['border_strong']}; border-radius: 7px; "
                        f"text-align: left; padding: 6px 10px; font-size: 12px; }}"
                        f"QPushButton:hover {{ background: {M['bg_hover']}; border-color: {M['accent']}; }}"
                    )
                    pb.clicked.connect(lambda _=False, txt=pr: self._trigger(txt))
                    cl.addWidget(pb)

                row.addWidget(card)
            lay.addLayout(row)

        lay.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

    def _trigger(self, prompt_text: str) -> None:
        if self._on_try:
            self._on_try(prompt_text)


def _badge_style(state: str) -> tuple[str, str]:
    """Return (label_text, qss) for honest backend status."""
    if state == integrations.STATE_CONNECTED:
        return (
            "CONNECTED",
            "background: rgba(34, 197, 94, 0.14); color: #4ADE80; "
            "border: 1px solid rgba(34, 197, 94, 0.42); border-radius: 10px; padding: 2px 9px;",
        )
    if state == integrations.STATE_CONNECTING:
        return (
            "CONNECTING…",
            "background: rgba(119, 112, 234, 0.16); color: #A5B4FC; "
            "border: 1px solid rgba(119, 112, 234, 0.45); border-radius: 10px; padding: 2px 9px;",
        )
    if state == integrations.STATE_AUTH_EXPIRED:
        return (
            "AUTHENTICATION EXPIRED",
            "background: rgba(245, 158, 11, 0.16); color: #FCD34D; "
            "border: 1px solid rgba(245, 158, 11, 0.45); border-radius: 10px; padding: 2px 9px;",
        )
    if state == integrations.STATE_PERMISSION_REQUIRED:
        return (
            "PERMISSION REQUIRED",
            "background: rgba(245, 158, 11, 0.16); color: #FCD34D; "
            "border: 1px solid rgba(245, 158, 11, 0.45); border-radius: 10px; padding: 2px 9px;",
        )
    if state == integrations.STATE_CONNECTION_ERROR:
        return (
            "CONNECTION ERROR",
            "background: rgba(239, 68, 68, 0.15); color: #FCA5A5; "
            "border: 1px solid rgba(239, 68, 68, 0.45); border-radius: 10px; padding: 2px 9px;",
        )
    if state == integrations.STATE_NOT_CONFIGURED:
        return (
            "NOT CONFIGURED",
            f"background: {M['bg_elevated']}; color: {M['text_muted']}; "
            f"border: 1px solid {M['border_strong']}; border-radius: 10px; padding: 2px 9px;",
        )
    return (
        "NOT CONNECTED",
        f"background: {M['bg_elevated']}; color: {M['text_secondary']}; "
        f"border: 1px solid {M['border_strong']}; border-radius: 10px; padding: 2px 9px;",
    )


class SettingsWorkspace(QWidget):
    """Refined Untitled-UI-style Settings & Real Integrations workspace."""

    back_requested = pyqtSignal()
    _integ_updated = pyqtSignal(dict)
    _integ_toast = pyqtSignal(str, bool)
    _drive_folders_loaded = pyqtSignal(list, str)
    _update_check_done = pyqtSignal(str)
    _or_models_loaded = pyqtSignal(list, str)
    _or_key_verified = pyqtSignal(bool, str, str, object)
    _gemini_key_verified = pyqtSignal(bool, str, str, object)

    _CATEGORIES = [
        ("appearance", "palette", "Appearance", None),
        ("engine", "cpu", "AI Engine & Models", None),
        ("audio", "headphones", "Audio & Microphone", None),
        ("integrations", "layers", "Integrations & Plugins", "0"),
        ("memory", "database", "Memory & Context", None),
        ("remote", "radio", "Remote & System", None),
        ("assistant", "bot", "Assistant Preferences", None),
        ("updates", "refresh", "Software Updates", None),
    ]

    def __init__(self, callbacks: dict[str, Callable[..., Any]], parent=None):
        super().__init__(parent)
        self._cb = callbacks
        self._integ_widgets: dict[str, dict[str, Any]] = {}
        self._filter_mode = "all"
        self._integ_count_pill: QLabel | None = None
        self._active_config_id: str | None = None
        self.setStyleSheet(f"background: {M['bg_app']}; {_input_style()}")

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Secondary Sidebar (238px, #1D2028) ──────────────────────────────
        side = QWidget()
        side.setFixedWidth(238)
        side.setStyleSheet(
            f"background: {M['bg_sidebar']}; border-right: 1px solid {M['border']};"
        )
        s_lay = QVBoxLayout(side)
        s_lay.setContentsMargins(14, 16, 14, 16)
        s_lay.setSpacing(10)

        from core.paths import resource_path

        id_row = QHBoxLayout()
        id_row.setSpacing(10)
        badge = QLabel()
        badge.setFixedSize(28, 28)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _brand_ico = resource_path("assets/icons/jarvis-64.png")
        if not _brand_ico.exists():
            _brand_ico = resource_path("config/jarvis-64.png")
        if _brand_ico.exists():
            badge.setPixmap(
                QPixmap(str(_brand_ico)).scaled(
                    28, 28,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            badge.setStyleSheet("background: transparent; border: none;")
        else:
            badge.setText("J")
            badge.setFont(QFont(UI_FONT, 11, QFont.Weight.Bold))
            badge.setStyleSheet(
                f"background: {M['accent']}; color: #fff; border-radius: 14px; border: none;"
            )
        id_col = QVBoxLayout()
        id_col.setSpacing(1)
        id_title = QLabel("JARVIS")
        id_title.setFont(QFont(UI_FONT, 10, QFont.Weight.DemiBold))
        id_title.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        id_sub = QLabel("jarvis.local")
        id_sub.setFont(QFont(UI_FONT, 8))
        id_sub.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        id_col.addWidget(id_title)
        id_col.addWidget(id_sub)

        chev = QLabel()
        chev.setPixmap(svg_pixmap("chevron-down", M["text_muted"], 14))
        chev.setStyleSheet("background: transparent; border: none;")
        id_row.addWidget(badge)
        id_row.addLayout(id_col)
        id_row.addStretch()
        id_row.addWidget(chev)
        s_lay.addLayout(id_row)
        s_lay.addSpacing(4)

        lbl_settings = QLabel("Settings")
        lbl_settings.setFont(QFont(UI_FONT, 11, QFont.Weight.DemiBold))
        lbl_settings.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        s_lay.addWidget(lbl_settings)

        search_box = QFrame()
        search_box.setFixedHeight(34)
        search_box.setStyleSheet(
            f"background: {M['bg_input']}; border: 1px solid {M['border_strong']}; border-radius: 8px;"
        )
        sb_lay = QHBoxLayout(search_box)
        sb_lay.setContentsMargins(10, 0, 10, 0)
        sb_lay.setSpacing(7)
        s_ico = QLabel()
        s_ico.setPixmap(svg_pixmap("search", M["text_muted"], 14))
        s_ico.setStyleSheet("background: transparent; border: none;")
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search settings…")
        self._search.setStyleSheet(
            f"background: transparent; border: none; padding: 0; color: {M['text_primary']}; font-size: 12px;"
        )
        self._search.textChanged.connect(self._filter_nav)
        sb_lay.addWidget(s_ico)
        sb_lay.addWidget(self._search, stretch=1)
        s_lay.addWidget(search_box)
        s_lay.addSpacing(2)

        self._nav_rows: dict[str, tuple[QPushButton, str]] = {}
        self._stack = QStackedWidget()
        for idx, (key, icon_name, title, count_badge) in enumerate(self._CATEGORIES):
            btn = QPushButton(f"  {title.replace('&', '&&')}")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(34)
            btn.setIconSize(QSize(16, 16))
            btn.setFont(QFont(UI_FONT, 10))
            btn.clicked.connect(lambda _=False, k=key, i=idx: self._select(k, i))

            if count_badge is not None:
                bl = QHBoxLayout(btn)
                bl.setContentsMargins(0, 0, 8, 0)
                bl.addStretch()
                pill = QLabel(count_badge)
                pill.setFixedSize(22, 18)
                pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pill.setFont(QFont(UI_FONT, 8, QFont.Weight.DemiBold))
                pill.setStyleSheet(
                    f"background: {M['bg_elevated']}; color: {M['text_secondary']}; "
                    f"border-radius: 9px; border: none;"
                )
                if key == "integrations":
                    self._integ_count_pill = pill
                bl.addWidget(pill)

            self._nav_rows[key] = (btn, icon_name)
            s_lay.addWidget(btn)

        s_lay.addStretch()

        back_btn = QPushButton("  Back to Dashboard")
        back_btn.setIcon(svg_icon("arrow-left", M["text_secondary"], 14))
        back_btn.setIconSize(QSize(14, 14))
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setStyleSheet(_btn_secondary())
        back_btn.clicked.connect(self.back_requested.emit)
        s_lay.addWidget(back_btn)

        root.addWidget(side)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(f"background: {M['bg_app']}; border: none;")
        self._scroll.setWidget(self._stack)
        root.addWidget(self._scroll, stretch=1)

        self._integ_updated.connect(self._apply_integration_status)
        self._integ_toast.connect(self._show_integ_status)
        self._drive_folders_loaded.connect(self._on_drive_folders_loaded)
        self._or_models_loaded.connect(self._on_or_models_loaded)
        self._or_key_verified.connect(self._on_or_key_verified)
        self._gemini_key_verified.connect(self._on_gemini_key_verified)

        self._build_pages()
        self._select("appearance", 0)

        integrations.verify_all_saved_async(on_each=lambda st: self._integ_updated.emit(st))

    def select_category(self, key: str) -> None:
        for idx, (k, _, _, _) in enumerate(self._CATEGORIES):
            if k == key:
                self._select(k, idx)
                break

    def sync_accent_hex(self, hex_col: str) -> None:
        """Keep Appearance Hologram Accent combo & status synced without firing change signals."""
        if not hasattr(self, "_acc_cb"):
            return
        hx = (hex_col or "").strip().lower()
        match_idx = 6  # Custom Hue
        for idx, val in getattr(self, "_acc_map", {}).items():
            if val.lower() == hx:
                match_idx = idx
                break
        self._acc_cb.blockSignals(True)
        self._acc_cb.setCurrentIndex(match_idx)
        self._acc_cb.blockSignals(False)
        if hasattr(self, "_accent_status_lbl") and hx:
            self._accent_status_lbl.setText(f"Hologram accent: {hx.upper()}")

    def _select(self, key: str, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        for k, (btn, icon_name) in self._nav_rows.items():
            active = k == key
            btn.setChecked(active)
            btn.setIcon(svg_icon(icon_name, M["text_primary"] if active else M["text_secondary"], 16))
            if active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {M['bg_elevated']}; color: {M['text_primary']};
                        border: 1px solid {M['border_strong']}; border-radius: 7px; text-align: left; padding: 0 10px;
                        font-weight: 600;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; color: {M['text_secondary']};
                        border: none; border-radius: 7px; text-align: left; padding: 0 10px;
                    }}
                    QPushButton:hover {{ background: {M['bg_hover']}; color: {M['text_primary']}; }}
                """)

    def _filter_nav(self, text: str) -> None:
        q = text.strip().lower()
        for key, _, title, _ in self._CATEGORIES:
            self._nav_rows[key][0].setVisible((not q) or (q in title.lower()))

    def _page_shell(self, title: str, subtitle: str) -> tuple[QWidget, QVBoxLayout, QLabel]:
        page = QWidget()
        page.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(40, 32, 40, 36)
        lay.setSpacing(18)

        hdr = QLabel(title)
        hdr.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        lay.addWidget(hdr)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setFont(QFont(UI_FONT, 10))
            sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
            lay.addWidget(sub)
            lay.addWidget(_divider())

        status = QLabel("")
        status.setFont(QFont(UI_FONT, 10))
        status.setStyleSheet(f"color: {M['ok']}; background: transparent;")
        return page, lay, status

    def _row(self, parent_lay: QVBoxLayout, label: str, desc: str, ctrl: QWidget) -> None:
        row = QHBoxLayout()
        row.setSpacing(28)
        left = QVBoxLayout()
        left.setSpacing(3)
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
        left_w.setFixedWidth(280)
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
        self._stack.addWidget(self._page_updates())

    # ── 1. Appearance ───────────────────────────────────────────────────────
    def _page_appearance(self) -> QWidget:
        page, lay, status = self._page_shell("Appearance settings", "")

        sub_hdr = QLabel("Appearance")
        sub_hdr.setFont(QFont(UI_FONT, 12, QFont.Weight.DemiBold))
        sub_hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub_desc = QLabel("Change how JARVIS looks and feels on your desktop.")
        sub_desc.setFont(QFont(UI_FONT, 10))
        sub_desc.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        lay.addWidget(sub_hdr)
        lay.addWidget(sub_desc)
        lay.addWidget(_divider())

        cards_wrap = QWidget()
        cw_lay = QHBoxLayout(cards_wrap)
        cw_lay.setContentsMargins(0, 0, 0, 0)
        cw_lay.setSpacing(14)
        cur_style = config_manager.get_hud_style()
        self._card_face = _ThemePreviewCard("face", "3D Hologram Face", M["bg_app"], M["accent"], cur_style == "face", mode="theme")
        self._card_core = _ThemePreviewCard("core", "Reactor Core", M["bg_app"], M["holo_cyan"], cur_style != "face", mode="theme")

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

        brief_tg = ModernToggle(config_manager.get_brief_enabled())
        brief_tg.toggled.connect(lambda v: (
            config_manager.save_brief_enabled(v),
            status.setText(f"Compact brief responses {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Compact responses", "Keep spoken and HUD output concise by default.", brief_tg)

        shaded_tg = ModernToggle(True)
        shaded_tg.toggled.connect(lambda v: (
            self._cb["set_avatar_shaded"](v) if self._cb.get("set_avatar_shaded") else None,
            status.setText(f"3D hologram mode: {'Shaded + Mesh' if v else 'Glass Wireframe'}."),
        ))
        self._row(lay, "Solid hologram shading", "Render shaded cyan facets under the 3D wireframe (off = glass wireframe).", shaded_tg)

        vis_wrap = QWidget()
        vl = QHBoxLayout(vis_wrap)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(16)
        left_tg = ModernToggle(True)
        left_tg.toggled.connect(lambda v: self._cb["set_show_left"](v) if self._cb.get("set_show_left") else None)
        right_tg = ModernToggle(True)
        right_tg.toggled.connect(lambda v: self._cb["set_show_right"](v) if self._cb.get("set_show_right") else None)
        l_lbl = QLabel("Telemetry sidebar")
        l_lbl.setStyleSheet(f"color: {M['text_secondary']}; font-size: 12px;")
        r_lbl = QLabel("Activity & composer")
        r_lbl.setStyleSheet(f"color: {M['text_secondary']}; font-size: 12px;")
        vl.addWidget(left_tg)
        vl.addWidget(l_lbl)
        vl.addSpacing(8)
        vl.addWidget(right_tg)
        vl.addWidget(r_lbl)
        vl.addStretch()
        self._row(lay, "Dashboard panels", "Show or hide the telemetry sidebar and activity panel.", vis_wrap)

        acc_wrap = QWidget()
        al = QHBoxLayout(acc_wrap)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(8)
        self._acc_cb = QComboBox()
        self._acc_cb.addItems([
            "Indigo Violet", "Cyan Hologram", "Sky Blue",
            "Emerald", "Amber Glow", "Rose", "Custom Hue",
        ])
        self._acc_cb.setFixedSize(190, 36)
        self._acc_cb.setStyleSheet(_input_style())
        self._acc_map = {
            0: "#7770ea", 1: "#00d4ff", 2: "#38bdf8",
            3: "#22c55e", 4: "#f59e0b", 5: "#f43f5e",
        }
        cur_accent = config_manager.get_ui_color("#7770ea")

        def _on_acc_combo(idx: int):
            hx = self._acc_map.get(idx)
            if not hx:
                return
            if self._cb.get("apply_accent"):
                self._cb["apply_accent"](hx)
            status.setText(f"Hologram accent updated ({hx.upper()}).")

        self._acc_cb.currentIndexChanged.connect(_on_acc_combo)
        al.addWidget(self._acc_cb)
        for idx, hx in self._acc_map.items():
            sw = QPushButton()
            sw.setFixedSize(24, 24)
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.setToolTip(hx.upper())
            sw.setStyleSheet(
                f"QPushButton {{ background: {hx}; border: 2px solid {M['border_strong']}; border-radius: 12px; }}"
                f"QPushButton:hover {{ border-color: #ffffff; }}"
            )
            sw.clicked.connect(lambda _=False, i=idx, col=hx: (
                self._acc_cb.blockSignals(True),
                self._acc_cb.setCurrentIndex(i),
                self._acc_cb.blockSignals(False),
                self._cb["apply_accent"](col) if self._cb.get("apply_accent") else None,
                status.setText(f"Hologram accent updated ({col.upper()})."),
            ))
            al.addWidget(sw)
        custom_btn = QPushButton("Hue Wheel…")
        custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        custom_btn.setStyleSheet(_btn_secondary())
        custom_btn.clicked.connect(
            lambda: (self._cb.get("open_hue_wheel") or self._cb.get("open_customize"))()
            if (self._cb.get("open_hue_wheel") or self._cb.get("open_customize")) else None
        )
        al.addWidget(custom_btn)
        al.addStretch()
        self._accent_status_lbl = status
        self.sync_accent_hex(cur_accent)
        self._row(lay, "Hologram accent", "Choose a preset swatch or open the full Hue Wheel.", acc_wrap)

        dens_wrap = QWidget()
        dw_lay = QHBoxLayout(dens_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(14)
        self._dens_def = _ThemePreviewCard("default", "Default", M["bg_rail"], M["accent"], True, mode="density")
        self._dens_cmp = _ThemePreviewCard("compact", "Compact", M["bg_rail"], M["holo_cyan"], False, mode="density")

        def _pick_dens(k: str):
            self._dens_def.set_selected(k == "default")
            self._dens_cmp.set_selected(k == "compact")
            if self._cb.get("set_compact"):
                self._cb["set_compact"](k == "compact")
            status.setText(f"Workspace density set to {k}.")

        self._dens_def.clicked.connect(_pick_dens)
        self._dens_cmp.clicked.connect(_pick_dens)
        dw_lay.addWidget(self._dens_def)
        dw_lay.addWidget(self._dens_cmp)
        dw_lay.addStretch()
        self._row(lay, "Workspace view", "How telemetry and activity panels are spaced in the app.", dens_wrap)

        fs_btn = QPushButton("Toggle Fullscreen  [F11]")
        fs_btn.setStyleSheet(_btn_secondary())
        fs_btn.setFixedWidth(200)
        fs_btn.clicked.connect(lambda: self._cb["toggle_fullscreen"]() if self._cb.get("toggle_fullscreen") else None)
        self._row(lay, "Window mode", "Switch between windowed desktop and fullscreen HUD.", fs_btn)

        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 2. AI Engine & Models ───────────────────────────────────────────────
    @staticmethod
    def _engine_combo_value(box: QComboBox) -> str:
        if box.isEditable():
            txt = box.currentText().strip()
            if not txt:
                return ""
            idx = box.findText(txt)
            if idx >= 0:
                data = box.itemData(idx)
                if data is not None and str(data).strip():
                    return str(data).strip()
            if " (" in txt and txt.endswith(")"):
                cand = txt[txt.rfind("(") + 1 : -1].strip()
                if cand and "/" in cand:
                    return cand
            return txt
        data = box.currentData()
        return str(data).strip() if data is not None else box.currentText().strip()

    def _refresh_openrouter_models(self, explicit: bool = True) -> None:
        ui = getattr(self, "_engine_ui", None)
        if not ui:
            return
        if ui.get("or_fetching"):
            return
        ui["or_fetching"] = True
        ui["or_refresh_btn"].setEnabled(False)
        if explicit:
            ui["status"].setText("Loading OpenRouter model catalog...")
        key_override = ui["or_key_in"].text().strip()

        def _work():
            try:
                from memory.config_manager import get_openrouter_key, scrub_secret
                from providers.llm_openrouter import discover_models

                api_key = key_override or get_openrouter_key() or ""
                models = discover_models(
                    api_key=api_key,
                    timeout=10.0,
                    user_filtered=bool(api_key),
                    use_cache=False,
                )
                self._or_models_loaded.emit(models, "")
            except Exception as e:
                from memory.config_manager import scrub_secret

                self._or_models_loaded.emit([], scrub_secret(str(e)))

        threading.Thread(target=_work, daemon=True).start()

    def _on_or_models_loaded(self, models: list, error: str) -> None:
        ui = getattr(self, "_engine_ui", None)
        if not ui:
            return
        ui["or_fetching"] = False
        ui["or_refresh_btn"].setEnabled(True)
        model_cb: QComboBox = ui["or_model_cb"]
        fb_cb: QComboBox = ui["or_fb_model_cb"]
        status: QLabel = ui["status"]

        if error and not models:
            status.setText(f"OpenRouter model discovery failed: {error}")
            return
        if not models:
            status.setText("OpenRouter returned an empty model list.")
            return

        saved_model = self._engine_combo_value(model_cb)
        saved_fb = self._engine_combo_value(fb_cb)

        model_cb.blockSignals(True)
        model_cb.clear()
        found_saved = False
        for item in models:
            mid = str(item.get("id") or "").strip()
            if not mid:
                continue
            label = str(item.get("display_label") or mid)
            model_cb.addItem(label, mid)
            if mid == saved_model:
                found_saved = True
        if saved_model:
            idx = model_cb.findData(saved_model)
            if idx >= 0:
                model_cb.setCurrentIndex(idx)
            else:
                model_cb.addItem(f"{saved_model} (unavailable in catalog)", saved_model)
                model_cb.setCurrentIndex(model_cb.count() - 1)
        elif model_cb.count() > 0:
            model_cb.setCurrentIndex(0)
        model_cb.blockSignals(False)

        fb_cb.blockSignals(True)
        fb_cb.clear()
        fb_cb.addItem("None", "")
        for item in models:
            mid = str(item.get("id") or "").strip()
            if mid:
                fb_cb.addItem(str(item.get("display_label") or mid), mid)
        if saved_fb:
            fidx = fb_cb.findData(saved_fb)
            if fidx < 0:
                fb_cb.addItem(f"{saved_fb} (unavailable in catalog)", saved_fb)
                fidx = fb_cb.count() - 1
            fb_cb.setCurrentIndex(fidx)
        else:
            fb_cb.setCurrentIndex(0)
        fb_cb.blockSignals(False)

        if saved_model and not found_saved:
            status.setText(
                f"Loaded {len(models)} OpenRouter models; saved model '{saved_model}' was not returned (may be unavailable)."
            )
        else:
            status.setText(f"Loaded {len(models)} OpenRouter models.")

    @staticmethod
    def _engine_snapshot() -> tuple:
        return (
            config_manager.get_provider_mode(),
            dict(config_manager.get_pipeline() or {}),
            dict(config_manager.get_provider_config("openrouter") or {}),
        )

    def _commit_engine_settings(self, payload: dict) -> bool:
        """Persist validated engine mode, pipeline, Ollama, and OpenRouter settings."""
        before = self._engine_snapshot()
        chosen = str(payload.get("chosen") or "gemini")
        ollama_cfg = dict(payload.get("ollama_cfg") or {})
        or_settings = dict(payload.get("or_settings") or {})

        if ollama_cfg:
            config_manager.save_provider_config("ollama", ollama_cfg)
        if or_settings:
            config_manager.save_provider_config("openrouter", or_settings)

        if chosen == "openrouter":
            pipe = dict(config_manager.get_pipeline() or {})
            pipe["llm"] = "openrouter"
            config_manager.save_providers(mode="pipeline", pipeline=pipe, creds={})
        elif chosen == "ollama":
            pipe = dict(config_manager.get_pipeline() or {})
            pipe["llm"] = "ollama"
            config_manager.save_providers(mode="pipeline", pipeline=pipe, creds={})
        elif chosen.startswith("pipeline:"):
            config_manager.save_provider_mode("pipeline")
        else:
            config_manager.save_provider_mode(chosen)

        try:
            from providers import registry
            registry.reset()
        except Exception:
            pass

        after = self._engine_snapshot()
        return before != after

    def _start_gemini_verification(self, new_gem_key: str, pending_commit: dict | None = None) -> None:
        ui = getattr(self, "_engine_ui", None)
        if not ui:
            return
        captured_key = str(new_gem_key or "").strip()
        ui["or_verify_btn"].setEnabled(False)
        ui["save_btn"].setEnabled(False)
        ui["status"].setText("Verifying Gemini API key...")

        def _gwork():
            _lbl, gok, gdetail = config_manager.verify_gemini_api_key(captured_key)
            self._gemini_key_verified.emit(bool(gok), str(gdetail), captured_key, pending_commit)

        threading.Thread(target=_gwork, daemon=True).start()

    def _on_or_key_verified(self, ok: bool, detail: str, key_used: str, pending_save: object) -> None:
        ui = getattr(self, "_engine_ui", None)
        if not ui:
            return
        ui["or_verify_btn"].setEnabled(True)
        ui["save_btn"].setEnabled(True)
        status: QLabel = ui["status"]
        if not ok:
            if isinstance(pending_save, dict):
                status.setText(f"OpenRouter key verification failed: {detail} — engine settings were not overwritten.")
            else:
                status.setText(f"OpenRouter key verification failed: {detail}")
            return

        if isinstance(pending_save, dict):
            if key_used:
                config_manager.save_openrouter_key(key_used)
                ui["or_key_in"].clear()
                ui["or_key_in"].setPlaceholderText(
                    f"Configured ({config_manager.mask_api_key(key_used)}) — paste new key to replace"
                )
            new_gem_key = str(pending_save.get("new_gem_key") or "").strip()
            if new_gem_key:
                self._start_gemini_verification(new_gem_key, pending_commit=pending_save)
                return

            changed = self._commit_engine_settings(pending_save)
            status.setText("OpenRouter API key verified, stored encrypted, and settings applied.")
            if changed and self._cb.get("on_engine_changed"):
                self._cb["on_engine_changed"]()
            self._refresh_openrouter_models(explicit=False)
        else:
            status.setText(f"OpenRouter API key valid ({detail}). Click Save Engine Settings to apply.")

    def _on_gemini_key_verified(self, ok: bool, detail: str, new_key: str, pending_commit: object = None) -> None:
        ui = getattr(self, "_engine_ui", None)
        if not ui:
            return
        ui["or_verify_btn"].setEnabled(True)
        ui["save_btn"].setEnabled(True)
        status: QLabel = ui["status"]
        if not ok:
            if isinstance(pending_commit, dict):
                status.setText(f"Gemini key verification failed: {detail} — engine settings were not overwritten.")
            else:
                status.setText(f"Gemini key verification failed: {detail}")
            return
        config_manager.save_api_keys(new_key)
        ui["gem_key_in"].clear()
        ui["gem_key_in"].setPlaceholderText("Configured (DPAPI encrypted) — paste new key to replace")
        if self._cb.get("on_gemini_configured"):
            self._cb["on_gemini_configured"]()
        if isinstance(pending_commit, dict):
            changed = self._commit_engine_settings(pending_commit)
            status.setText("Gemini API key verified, stored securely, and engine settings applied.")
            if changed and self._cb.get("on_engine_changed"):
                self._cb["on_engine_changed"]()
        else:
            status.setText("Gemini API key verified & saved securely.")

    def _page_engine(self) -> QWidget:
        page, lay, status = self._page_shell(
            "AI Engine & Models",
            "Configure Gemini Live, OpenRouter multi-model cloud routing, or local Ollama inference.",
        )

        cur_mode = config_manager.get_provider_mode() or "gemini"
        cur_pipe = dict(config_manager.get_pipeline() or {})
        cur_llm = str(cur_pipe.get("llm") or "")

        mode_cb = QComboBox()
        mode_cb.addItem("Gemini Live (Google Cloud)", "gemini")
        mode_cb.addItem("OpenRouter (Multi-Model Cloud)", "openrouter")
        mode_cb.addItem("Local / Ollama Pipeline", "ollama")
        if cur_mode == "pipeline" and cur_llm == "openrouter":
            mode_val = "openrouter"
        elif cur_mode == "pipeline" and cur_llm == "ollama":
            mode_val = "ollama"
        elif cur_mode == "pipeline" and cur_llm:
            mode_val = f"pipeline:{cur_llm}"
            mode_cb.addItem(f"Pipeline ({cur_llm})", mode_val)
        else:
            mode_val = "gemini"
        midx = mode_cb.findData(mode_val)
        if midx >= 0:
            mode_cb.setCurrentIndex(midx)
        mode_cb.setFixedSize(290, 36)
        mode_cb.setStyleSheet(_input_style())
        self._row(
            lay,
            "Active AI engine",
            "Select Gemini Live, OpenRouter multi-model cloud routing, or local Ollama.",
            mode_cb,
        )

        # ── OpenRouter configuration ────────────────────────────────────────
        or_cfg = config_manager.get_provider_config("openrouter") or {}
        or_key_wrap = QWidget()
        okl = QHBoxLayout(or_key_wrap)
        okl.setContentsMargins(0, 0, 0, 0)
        okl.setSpacing(8)
        or_key_in = QLineEdit("")
        or_key_in.setEchoMode(QLineEdit.EchoMode.Password)
        or_key_in.setPlaceholderText(
            f"Configured ({config_manager.mask_api_key(config_manager.get_openrouter_key())}) — paste new key to replace"
            if config_manager.is_openrouter_configured()
            else "sk-or-v1-..."
        )
        or_key_in.setFixedWidth(250)
        or_eye_btn = QPushButton("Show")
        or_eye_btn.setFixedWidth(64)
        or_eye_btn.setStyleSheet(_btn_secondary())

        def _toggle_or_eye():
            masked = or_key_in.echoMode() == QLineEdit.EchoMode.Password
            or_key_in.setEchoMode(QLineEdit.EchoMode.Normal if masked else QLineEdit.EchoMode.Password)
            or_eye_btn.setText("Hide" if masked else "Show")

        or_eye_btn.clicked.connect(_toggle_or_eye)

        or_verify_btn = QPushButton("Verify Key")
        or_verify_btn.setStyleSheet(_btn_secondary())

        or_get_btn = QPushButton("Get Key")
        or_get_btn.setStyleSheet(_btn_secondary())
        or_get_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://openrouter.ai/keys"))
        )

        or_rm_btn = QPushButton("Remove")
        or_rm_btn.setStyleSheet(_btn_secondary())

        def _remove_or_key():
            config_manager.delete_openrouter_key()
            or_key_in.clear()
            or_key_in.setPlaceholderText("sk-or-v1-...")
            try:
                from providers import registry
                registry.reset()
            except Exception:
                pass
            status.setText("Stored OpenRouter API key removed.")

        or_rm_btn.clicked.connect(_remove_or_key)

        okl.addWidget(or_key_in)
        okl.addWidget(or_eye_btn)
        okl.addWidget(or_verify_btn)
        okl.addWidget(or_get_btn)
        okl.addWidget(or_rm_btn)
        self._row(
            lay,
            "OpenRouter API key",
            f"Encrypted locally ({config_manager.openrouter_vault_backend()}); never shown in full.",
            or_key_wrap,
        )

        or_model_wrap = QWidget()
        oml = QHBoxLayout(or_model_wrap)
        oml.setContentsMargins(0, 0, 0, 0)
        oml.setSpacing(8)
        or_model_cb = QComboBox()
        or_model_cb.setEditable(True)
        or_model_cb.setFixedSize(290, 36)
        or_model_cb.setStyleSheet(_input_style())
        try:
            from providers.llm_openrouter import DEFAULT_MODEL, cached_model_info

            cached = cached_model_info()
            preset_models = (
                [(m["display_label"], m["id"]) for m in cached]
                if cached
                else [(f"{DEFAULT_MODEL}", DEFAULT_MODEL)]
            )
        except Exception:
            preset_models = [("openai/gpt-4o-mini", "openai/gpt-4o-mini")]
        for label, mid in preset_models:
            or_model_cb.addItem(label, mid)
        saved_or_model = str(or_cfg.get("model") or "openai/gpt-4o-mini").strip()
        sidx = or_model_cb.findData(saved_or_model)
        if sidx < 0:
            or_model_cb.addItem(saved_or_model, saved_or_model)
            sidx = or_model_cb.count() - 1
        or_model_cb.setCurrentIndex(sidx)

        or_refresh_btn = QPushButton("Refresh Models")
        or_refresh_btn.setStyleSheet(_btn_secondary())
        oml.addWidget(or_model_cb)
        oml.addWidget(or_refresh_btn)
        self._row(
            lay,
            "OpenRouter model",
            "Discover live models from OpenRouter or enter any OpenRouter model slug.",
            or_model_wrap,
        )

        or_fb_wrap = QWidget()
        ofl = QHBoxLayout(or_fb_wrap)
        ofl.setContentsMargins(0, 0, 0, 0)
        ofl.setSpacing(8)
        or_fb_model_cb = QComboBox()
        or_fb_model_cb.setEditable(True)
        or_fb_model_cb.setFixedSize(220, 36)
        or_fb_model_cb.setStyleSheet(_input_style())
        or_fb_model_cb.addItem("None", "")
        saved_fb_model = str(or_cfg.get("fallback_model") or "").strip()
        if saved_fb_model:
            or_fb_model_cb.addItem(saved_fb_model, saved_fb_model)
            or_fb_model_cb.setCurrentIndex(1)

        or_fb_prov_cb = QComboBox()
        or_fb_prov_cb.setFixedSize(140, 36)
        or_fb_prov_cb.setStyleSheet(_input_style())
        or_fb_prov_cb.addItem("Provider: None", "none")
        or_fb_prov_cb.addItem("Provider: Gemini", "gemini")
        or_fb_prov_cb.addItem("Provider: Ollama", "ollama")
        saved_fb_prov = str(or_cfg.get("fallback_provider") or "none").strip().lower()
        pidx = or_fb_prov_cb.findData(saved_fb_prov)
        or_fb_prov_cb.setCurrentIndex(pidx if pidx >= 0 else 0)
        ofl.addWidget(or_fb_model_cb)
        ofl.addWidget(or_fb_prov_cb)
        self._row(
            lay,
            "OpenRouter fallback",
            "Backup OpenRouter model and secondary provider on rate limits or outages.",
            or_fb_wrap,
        )

        # ── Gemini API key ──────────────────────────────────────────────────
        key_wrap = QWidget()
        kl = QHBoxLayout(key_wrap)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        key_in = QLineEdit("")
        key_in.setEchoMode(QLineEdit.EchoMode.Password)
        key_in.setPlaceholderText(
            "Configured (DPAPI encrypted) — paste new key to replace"
            if config_manager.is_configured()
            else "AIza..."
        )
        key_in.setFixedWidth(280)
        eye_btn = QPushButton("Show")
        eye_btn.setFixedWidth(68)
        eye_btn.setStyleSheet(_btn_secondary())

        def _toggle_eye():
            masked = key_in.echoMode() == QLineEdit.EchoMode.Password
            key_in.setEchoMode(QLineEdit.EchoMode.Normal if masked else QLineEdit.EchoMode.Password)
            eye_btn.setText("Hide" if masked else "Show")

        eye_btn.clicked.connect(_toggle_eye)
        get_key_btn = QPushButton("Get API Key")
        get_key_btn.setStyleSheet(_btn_secondary())
        get_key_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/apikey"))
        )
        rm_key_btn = QPushButton("Remove Key")
        rm_key_btn.setStyleSheet(_btn_secondary())

        def _remove_key():
            config_manager.delete_gemini_key()
            key_in.clear()
            key_in.setPlaceholderText("AIza...")
            status.setText("Stored Gemini API key removed.")

        rm_key_btn.clicked.connect(_remove_key)
        kl.addWidget(key_in)
        kl.addWidget(eye_btn)
        kl.addWidget(get_key_btn)
        kl.addWidget(rm_key_btn)
        self._row(
            lay,
            "Gemini API key",
            "Encrypted locally; never displayed after saving.",
            key_wrap,
        )

        ollama_cfg = config_manager.get_provider_config("ollama") or {}
        url_in = QLineEdit(ollama_cfg.get("base_url") or "http://127.0.0.1:11434/v1")
        url_in.setFixedWidth(356)
        self._row(lay, "Local / Ollama URL", "OpenAI-compatible endpoint for offline local models.", url_in)

        model_in = QLineEdit(ollama_cfg.get("model") or "qwen3:8b")
        model_in.setFixedWidth(260)
        self._row(lay, "Local model name", "Model tag served by Ollama or your local server.", model_in)

        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(10)
        save_btn = QPushButton("Save Engine Settings")
        save_btn.setStyleSheet(_btn_primary())

        self._engine_ui = {
            "mode_cb": mode_cb,
            "or_key_in": or_key_in,
            "or_verify_btn": or_verify_btn,
            "or_rm_btn": or_rm_btn,
            "or_model_cb": or_model_cb,
            "or_refresh_btn": or_refresh_btn,
            "or_fb_model_cb": or_fb_model_cb,
            "or_fb_prov_cb": or_fb_prov_cb,
            "gem_key_in": key_in,
            "save_btn": save_btn,
            "status": status,
            "or_fetching": False,
        }

        def _verify_or_key_clicked(*, pending_save: dict | None = None):
            # Capture plain strings on the Qt main thread; worker must never touch widgets.
            typed_key = or_key_in.text().strip()
            candidate = typed_key or (config_manager.get_openrouter_key() or "")
            if not candidate:
                status.setText("Enter an OpenRouter API key first.")
                return
            or_verify_btn.setEnabled(False)
            save_btn.setEnabled(False)
            status.setText("Verifying OpenRouter API key...")

            def _work():
                _lbl, ok, detail = config_manager.verify_openrouter_api_key(candidate)
                self._or_key_verified.emit(bool(ok), str(detail), typed_key, pending_save)

            threading.Thread(target=_work, daemon=True).start()

        or_verify_btn.clicked.connect(lambda: _verify_or_key_clicked(pending_save=None))
        or_refresh_btn.clicked.connect(lambda: self._refresh_openrouter_models(explicit=True))

        def _on_mode_changed():
            if mode_cb.currentData() == "openrouter" and config_manager.is_openrouter_configured():
                self._refresh_openrouter_models(explicit=True)

        mode_cb.currentIndexChanged.connect(_on_mode_changed)

        def _save_engine():
            chosen = str(mode_cb.currentData() or "gemini")
            new_gem_key = key_in.text().strip()
            new_or_key = or_key_in.text().strip()
            ollama_cfg = {"base_url": url_in.text().strip(), "model": model_in.text().strip()}
            or_settings = {
                "model": self._engine_combo_value(or_model_cb),
                "fallback_model": self._engine_combo_value(or_fb_model_cb),
                "fallback_provider": str(or_fb_prov_cb.currentData() or "none"),
            }

            if chosen == "openrouter" and not new_or_key and not config_manager.is_openrouter_configured():
                # Keep existing active engine and credentials untouched when required OpenRouter key is absent.
                config_manager.save_provider_config("ollama", ollama_cfg)
                if new_gem_key:
                    self._start_gemini_verification(new_gem_key, pending_commit=None)
                    return
                status.setText("OpenRouter cannot be activated without a verified OpenRouter API key.")
                return

            payload = {
                "chosen": chosen,
                "ollama_cfg": ollama_cfg,
                "or_settings": or_settings,
                "new_gem_key": new_gem_key,
            }

            if new_or_key:
                _verify_or_key_clicked(pending_save=payload)
                return

            if new_gem_key:
                self._start_gemini_verification(new_gem_key, pending_commit=payload)
                return

            changed = self._commit_engine_settings(payload)
            status.setText("AI engine configuration saved.")
            if changed and self._cb.get("on_engine_changed"):
                self._cb["on_engine_changed"]()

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
        self._row(lay, "Wake word", "Listen for 'Hey Jarvis' hands-free activation.", wake_tg)

        ptt_tg = ModernToggle(config_manager.get_push_to_talk_enabled())
        ptt_tg.toggled.connect(lambda v: (
            self._cb["toggle_ptt"](v) if self._cb.get("toggle_ptt") else config_manager.save_push_to_talk_enabled(v),
            status.setText(f"Push-to-talk {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Push-to-talk", "Hold hotkey to speak instead of continuous listening.", ptt_tg)

        brief_tg = ModernToggle(config_manager.get_brief_enabled())
        brief_tg.toggled.connect(lambda v: (
            config_manager.save_brief_enabled(v),
            status.setText(f"Brief replies {'enabled' if v else 'disabled'}."),
        ))
        self._row(lay, "Brief spoken replies", "Keep spoken responses short and direct.", brief_tg)

        dev_btn = QPushButton("Configure Input / Output Devices…")
        dev_btn.setStyleSheet(_btn_secondary())
        dev_btn.setFixedWidth(250)
        dev_btn.clicked.connect(lambda: self._cb["open_audio"]() if self._cb.get("open_audio") else None)
        self._row(lay, "Audio hardware", "Select microphone and speaker output devices.", dev_btn)

        lay.addWidget(status)
        lay.addStretch()
        return page

    # ── 4. Integrations & Plugins (Honest Backend State + Real Verification) ─
    def _page_integrations(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet(f"background: {M['bg_app']};")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(30, 28, 30, 32)
        lay.setSpacing(15)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(14)
        hdr_icon = QLabel()
        hdr_icon.setFixedSize(42, 42)
        hdr_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr_icon.setPixmap(svg_pixmap("layers", M["text_primary"], 18))
        hdr_icon.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        hdr = QLabel("Integrations")
        hdr.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {M['text_primary']}; background: transparent;")
        sub = QLabel(
            f"Real OAuth 2.0 & Cloud API connections · Encrypted via {integrations.vault_backend()}"
        )
        sub.setFont(QFont(UI_FONT, 10))
        sub.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")
        hdr_col.addWidget(hdr)
        hdr_col.addWidget(sub)
        hdr_row.addWidget(hdr_icon)
        hdr_row.addLayout(hdr_col)
        hdr_row.addStretch()

        verify_all_btn = QPushButton("  Verify All")
        verify_all_btn.setIcon(svg_icon("refresh-cw", M["text_primary"], 13))
        verify_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        verify_all_btn.setStyleSheet(_btn_secondary())
        verify_all_btn.clicked.connect(lambda: self._verify_all_clicked())
        hdr_row.addWidget(verify_all_btn)

        lay.addLayout(hdr_row)
        lay.addWidget(_divider())

        self._integ_status_lbl = QLabel("")
        self._integ_status_lbl.setFont(QFont(UI_FONT, 10))
        self._integ_status_lbl.setWordWrap(True)
        self._integ_status_lbl.setStyleSheet(f"color: {M['text_secondary']}; background: transparent;")

        seg = QFrame()
        seg.setStyleSheet(
            f"background: {M['bg_sidebar']}; border: 1px solid {M['border_strong']}; border-radius: 8px;"
        )
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(4)
        self._filter_btns: dict[str, QPushButton] = {}
        for fk, fl in (("all", "All apps"), ("connected", "Connected"), ("disconnected", "Not connected")):
            fb = QPushButton(fl)
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.clicked.connect(lambda _=False, m=fk: self._apply_integ_filter(m))
            self._filter_btns[fk] = fb
            seg_lay.addWidget(fb)
        seg_wrap = QHBoxLayout()
        seg_wrap.addWidget(seg)
        seg_wrap.addStretch()
        lay.addLayout(seg_wrap)

        ids_order = ["google_drive", "gmail", "calendar", "whatsapp"]
        self._integ_widgets.clear()
        for i in range(0, len(ids_order), 2):
            row = QHBoxLayout()
            row.setSpacing(14)
            for iid in ids_order[i:i + 2]:
                row.addWidget(self._build_integration_card(iid))
            lay.addLayout(row)

        self._cfg_drawer = QFrame()
        self._cfg_drawer.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        self._cfg_drawer.hide()
        self._cfg_drawer_lay = QVBoxLayout(self._cfg_drawer)
        self._cfg_drawer_lay.setContentsMargins(20, 16, 20, 18)
        self._cfg_drawer_lay.setSpacing(10)
        lay.addWidget(self._cfg_drawer)

        mgr_row = QHBoxLayout()
        mgr_row.setSpacing(10)
        pm_btn = QPushButton("Manage All Plugins…")
        pm_btn.setStyleSheet(_btn_secondary())
        pm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pm_btn.clicked.connect(lambda: self._cb["open_plugins"]() if self._cb.get("open_plugins") else None)
        ps_btn = QPushButton("All Plugin Schemas…")
        ps_btn.setStyleSheet(_btn_secondary())
        ps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ps_btn.clicked.connect(lambda: self._cb["open_plugin_settings"]() if self._cb.get("open_plugin_settings") else None)
        mgr_row.addWidget(pm_btn)
        mgr_row.addWidget(ps_btn)
        mgr_row.addStretch()
        lay.addLayout(mgr_row)
        lay.addWidget(self._integ_status_lbl)
        lay.addStretch()

        for iid in ids_order:
            self._apply_integration_status(integrations.get_status(iid))
        self._apply_integ_filter("all")
        return page

    def _build_integration_card(self, iid: str) -> QFrame:
        st = integrations.get_status(iid)
        plugin_key_map = {
            "google_drive": "google_drive",
            "gmail": "gmail_send_email",
            "calendar": "calendar_create_event",
            "whatsapp": "whatsapp_send_message",
        }
        plugin_id = plugin_key_map[iid]

        card = QFrame()
        card.setStyleSheet(
            f"background: {M['bg_card']}; border: 1px solid {M['border_strong']}; border-radius: 10px;"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        ic = QLabel()
        ic.setFixedSize(40, 40)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setPixmap(brand_pixmap(iid, 22))
        ic.setStyleSheet(
            f"background: {M['bg_elevated']}; border: 1px solid {M['border_strong']}; border-radius: 9px;"
        )

        meta = QVBoxLayout()
        meta.setSpacing(2)
        nl = QLabel(st["name"])
        nl.setFont(QFont(UI_FONT, 11, QFont.Weight.DemiBold))
        nl.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        dm = QLabel(st["domain"])
        dm.setFont(QFont(UI_FONT, 8))
        dm.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        meta.addWidget(nl)
        meta.addWidget(dm)

        tg_col = QVBoxLayout()
        tg_col.setSpacing(2)
        tg_col.setAlignment(Qt.AlignmentFlag.AlignRight)
        tg = ModernToggle(config_manager.get_plugin_enabled(plugin_id))
        tg.setToolTip("Enable or disable this tool for JARVIS voice commands (does not change OAuth connection)")
        tg.toggled.connect(lambda v, p_id=plugin_id, p_n=st["name"]: (
            config_manager.save_plugin_enabled(p_id, v),
            self._show_integ_status(f"{p_n} voice tool {'enabled' if v else 'disabled'} (authentication unchanged).", True),
        ))
        tg_lbl = QLabel("Tool")
        tg_lbl.setFont(QFont(UI_FONT, 7))
        tg_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tg_lbl.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        tg_col.addWidget(tg, alignment=Qt.AlignmentFlag.AlignRight)
        tg_col.addWidget(tg_lbl, alignment=Qt.AlignmentFlag.AlignRight)

        top.addWidget(ic)
        top.addLayout(meta)
        top.addStretch()
        top.addLayout(tg_col)
        cl.addLayout(top)

        st_row = QHBoxLayout()
        st_row.setSpacing(8)
        badge = QLabel("NOT CONNECTED")
        badge.setFont(QFont(UI_FONT, 8, QFont.Weight.Bold))
        acct_lbl = QLabel("")
        acct_lbl.setFont(QFont(UI_FONT, 8))
        acct_lbl.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
        st_row.addWidget(badge)
        st_row.addWidget(acct_lbl, stretch=1)
        cl.addLayout(st_row)

        dl_txt = QLabel(st["description"])
        dl_txt.setFont(QFont(UI_FONT, 9))
        dl_txt.setWordWrap(True)
        dl_txt.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
        cl.addWidget(dl_txt)

        info_lbl = QLabel("")
        info_lbl.setFont(QFont(UI_FONT, 8))
        info_lbl.setWordWrap(True)
        info_lbl.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        cl.addWidget(info_lbl)

        foot = QHBoxLayout()
        foot.setSpacing(6)

        primary_btn = QPushButton("Connect")
        primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        primary_btn.clicked.connect(lambda _=False, idx=iid: self._on_primary_clicked(idx))

        reconn_btn = QPushButton("Reconnect")
        reconn_btn.setStyleSheet(_btn_compact_secondary())
        reconn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reconn_btn.clicked.connect(lambda _=False, idx=iid: self._on_secondary_auth_clicked(idx))

        test_btn = QPushButton("Test Connection")
        test_btn.setStyleSheet(_btn_compact_secondary())
        test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        test_btn.clicked.connect(lambda _=False, idx=iid: self._start_test(idx))

        cfg_btn = QPushButton("Configure")
        cfg_btn.setIcon(svg_icon("settings", M["text_secondary"], 12))
        cfg_btn.setIconSize(QSize(12, 12))
        cfg_btn.setStyleSheet(_btn_compact_secondary())
        cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cfg_btn.clicked.connect(lambda _=False, idx=iid: self._open_config_drawer(idx))

        foot.addWidget(primary_btn)
        foot.addWidget(reconn_btn)
        foot.addWidget(test_btn)
        foot.addWidget(cfg_btn)
        foot.addStretch()
        cl.addLayout(foot)

        self._integ_widgets[iid] = {
            "card": card,
            "badge": badge,
            "acct": acct_lbl,
            "info": info_lbl,
            "primary_btn": primary_btn,
            "reconn_btn": reconn_btn,
            "test_btn": test_btn,
            "connected": False,
            "state": st["state"],
        }
        return card

    def _apply_integ_filter(self, mode: str) -> None:
        self._filter_mode = mode
        for k, b in self._filter_btns.items():
            act = k == mode
            b.setStyleSheet(
                f"QPushButton {{ background: {M['bg_elevated'] if act else 'transparent'}; "
                f"color: {M['text_primary'] if act else M['text_secondary']}; "
                f"border: none; border-radius: 6px; padding: 5px 12px; font-weight: {'600' if act else '500'}; }}"
            )
        for w in self._integ_widgets.values():
            is_conn = bool(w["connected"])
            w["card"].setVisible(
                True if mode == "all" else (is_conn if mode == "connected" else not is_conn)
            )

    def _apply_integration_status(self, st: dict[str, Any]) -> None:
        iid = st["id"]
        w = self._integ_widgets.get(iid)
        if not w:
            return
        state = st["state"]
        connected = bool(st["connected"])
        w["connected"] = connected
        w["state"] = state

        lbl_txt, pill_css = _badge_style(state)
        w["badge"].setText(lbl_txt)
        w["badge"].setStyleSheet(pill_css)

        w["acct"].setText(st.get("account") or "")

        checked = st.get("last_checked") or ""
        checked_short = checked[:19].replace("T", " ") if checked else "Never verified"
        if st.get("error"):
            w["info"].setText(f"{st['error']}  (Last check: {checked_short})")
            w["info"].setStyleSheet(
                f"color: {'#FCA5A5' if state == integrations.STATE_CONNECTION_ERROR else '#FCD34D'}; "
                "background: transparent; border: none;"
            )
        else:
            sync_part = f" · Last sync: {st['last_sync'][:16].replace('T', ' ')}" if st.get("last_sync") else ""
            w["info"].setText(f"{st.get('detail') or ''}  · Last check: {checked_short}{sync_part}".strip(" ·"))
            w["info"].setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")

        pbtn: QPushButton = w["primary_btn"]
        rbtn: QPushButton = w["reconn_btn"]
        pbtn.setEnabled(True)
        if state == integrations.STATE_CONNECTING:
            pbtn.setText("Connecting…")
            pbtn.setIcon(svg_icon("refresh-cw", "#ffffff", 12))
            pbtn.setStyleSheet(_btn_compact_secondary())
            pbtn.setEnabled(False)
            rbtn.hide()
        elif connected:
            pbtn.setText("Disconnect")
            pbtn.setIcon(svg_icon("x", "#FCA5A5", 12))
            pbtn.setStyleSheet(_btn_compact_danger())
            rbtn.setText("Reconnect")
            rbtn.show()
        elif state in (integrations.STATE_AUTH_EXPIRED, integrations.STATE_PERMISSION_REQUIRED):
            pbtn.setText("Reconnect")
            pbtn.setIcon(svg_icon("refresh-cw", "#ffffff", 12))
            pbtn.setStyleSheet(_btn_compact_primary())
            rbtn.setText("Disconnect")
            rbtn.show()
        elif state == integrations.STATE_NOT_CONFIGURED:
            pbtn.setText("Setup")
            pbtn.setIcon(svg_icon("settings", M["text_primary"], 12))
            pbtn.setStyleSheet(_btn_compact_secondary())
            rbtn.hide()
        else:
            pbtn.setText("Connect")
            pbtn.setIcon(svg_icon("plug", "#ffffff", 12))
            pbtn.setStyleSheet(_btn_compact_primary())
            rbtn.hide()

        conn_count = sum(1 for item in self._integ_widgets.values() if item["connected"])
        if self._integ_count_pill is not None:
            self._integ_count_pill.setText(str(conn_count))
        self._apply_integ_filter(self._filter_mode)

    def _show_integ_status(self, text: str, ok: bool) -> None:
        self._integ_status_lbl.setText(text)
        self._integ_status_lbl.setStyleSheet(
            f"color: {M['ok'] if ok else M['danger']}; background: transparent;"
        )

    def _on_primary_clicked(self, iid: str) -> None:
        w = self._integ_widgets.get(iid) or {}
        state = w.get("state")
        if w.get("connected"):
            self._start_disconnect(iid)
        elif state == integrations.STATE_NOT_CONFIGURED or integrations.INTEGRATIONS_META[iid]["kind"] != "google_oauth":
            self._open_config_drawer(iid)
        else:
            self._start_connect(iid)

    def _on_secondary_auth_clicked(self, iid: str) -> None:
        w = self._integ_widgets.get(iid) or {}
        if w.get("reconn_btn") and w["reconn_btn"].text() == "Disconnect":
            self._start_disconnect(iid)
        else:
            self._start_connect(iid)

    def _start_connect(self, iid: str) -> None:
        if integrations.INTEGRATIONS_META[iid]["kind"] != "google_oauth":
            self._open_config_drawer(iid)
            return
        st = integrations.get_status(iid)
        st["state"] = integrations.STATE_CONNECTING
        st["connected"] = False
        st["detail"] = "Opening browser for Google OAuth 2.0 consent (PKCE + state validation)…"
        st["error"] = ""
        self._apply_integration_status(st)
        self._show_integ_status(f"Opening browser to authenticate {st['name']}…", True)

        def _worker():
            res = integrations.connect_google(iid)
            self._integ_updated.emit(res)
            ok = bool(res.get("connected"))
            self._integ_toast.emit(
                res.get("detail") if ok else (res.get("error") or res.get("detail") or "Connection failed."),
                ok,
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _start_disconnect(self, iid: str) -> None:
        self._show_integ_status(f"Revoking and disconnecting {integrations.INTEGRATIONS_META[iid]['name']}…", True)

        def _worker():
            res = integrations.disconnect(iid)
            self._integ_updated.emit(res)
            self._integ_toast.emit(f"{res['name']} disconnected and credentials cleared.", True)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_test(self, iid: str) -> None:
        name = integrations.INTEGRATIONS_META[iid]["name"]
        self._show_integ_status(f"Testing live API connection for {name}…", True)

        def _worker():
            res = integrations.test_connection(iid)
            self._integ_updated.emit(res)
            ok = bool(res.get("connected"))
            self._integ_toast.emit(
                f"{name}: {res.get('detail')}" if ok else f"{name} ({res['state']}): {res.get('error') or res.get('detail')}",
                ok,
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _verify_all_clicked(self) -> None:
        self._show_integ_status("Verifying all configured integrations against live APIs…", True)

        def _worker():
            for iid in ("google_drive", "gmail", "calendar", "whatsapp"):
                res = integrations.test_connection(iid)
                self._integ_updated.emit(res)
            self._integ_toast.emit("Verification pass completed across all integrations.", True)

        threading.Thread(target=_worker, daemon=True).start()

    def _clear_cfg_drawer(self) -> None:
        while self._cfg_drawer_lay.count():
            item = self._cfg_drawer_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    si = sub.takeAt(0)
                    if si.widget() is not None:
                        si.widget().hide()
                        si.widget().deleteLater()

    def _open_config_drawer(self, iid: str) -> None:
        if self._cfg_drawer.isVisible() and self._active_config_id == iid:
            self._cfg_drawer.hide()
            self._active_config_id = None
            return

        self._active_config_id = iid
        self._clear_cfg_drawer()
        meta = integrations.INTEGRATIONS_META[iid]

        hdr_row = QHBoxLayout()
        ttl = QLabel(f"{meta['name']} Configuration")
        ttl.setFont(QFont(UI_FONT, 12, QFont.Weight.DemiBold))
        ttl.setStyleSheet(f"color: {M['text_primary']}; background: transparent; border: none;")
        close_b = QPushButton("Close")
        close_b.setStyleSheet(_btn_secondary())
        close_b.clicked.connect(lambda: (self._cfg_drawer.hide(), setattr(self, "_active_config_id", None)))
        hdr_row.addWidget(ttl)
        hdr_row.addStretch()
        hdr_row.addWidget(close_b)
        self._cfg_drawer_lay.addLayout(hdr_row)

        hint = QLabel(meta["setup_hint"])
        hint.setWordWrap(True)
        hint.setFont(QFont(UI_FONT, 9))
        hint.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
        self._cfg_drawer_lay.addWidget(hint)

        if meta["kind"] == "google_oauth":
            self._populate_google_drawer(iid, meta)
        else:
            self._populate_whatsapp_drawer()

        self._cfg_drawer.show()

    def _populate_google_drawer(self, iid: str, meta: dict[str, Any]) -> None:
        from core import drive_sync

        client_path = integrations.find_google_oauth_client()
        client_row = QHBoxLayout()
        c_lbl = QLabel(
            f"OAuth Client JSON: {client_path.name}" if client_path else "OAuth Client JSON: Not Configured (missing)"
        )
        c_lbl.setFont(QFont(UI_FONT, 9))
        c_lbl.setStyleSheet(
            f"color: {M['ok'] if client_path else M['warn']}; background: transparent; border: none;"
        )
        imp_btn = QPushButton("Import OAuth Client JSON…")
        imp_btn.setStyleSheet(_btn_secondary())

        def _pick_oauth():
            fpath, _ = QFileDialog.getOpenFileName(
                self, "Select Google Cloud Desktop OAuth Client JSON", "", "JSON Files (*.json)"
            )
            if not fpath:
                return
            ok, msg = integrations.import_google_oauth_client(fpath)
            self._show_integ_status(msg, ok)
            if ok:
                for g_id in ("google_drive", "gmail", "calendar"):
                    self._apply_integration_status(integrations.get_status(g_id))
                c_lbl.setText("OAuth Client JSON: credentials_google.json")
                c_lbl.setStyleSheet(f"color: {M['ok']}; background: transparent; border: none;")

        imp_btn.clicked.connect(_pick_oauth)
        client_row.addWidget(c_lbl)
        client_row.addStretch()
        client_row.addWidget(imp_btn)
        self._cfg_drawer_lay.addLayout(client_row)

        scopes_lbl = QLabel("Requested OAuth Scopes: " + ", ".join(meta["scopes"]))
        scopes_lbl.setWordWrap(True)
        scopes_lbl.setFont(QFont(UI_FONT, 8))
        scopes_lbl.setStyleSheet(f"color: {M['text_muted']}; background: transparent; border: none;")
        self._cfg_drawer_lay.addWidget(scopes_lbl)

        if iid == "google_drive":
            cfg = config_manager.get_plugin_config("google_drive")
            self._drive_folders_box = QTextEdit()
            self._drive_folders_box.setFixedHeight(68)
            self._drive_folders_box.setPlaceholderText("Paste Google Drive folder links or IDs (one per line)")
            raw_f = cfg.get("folder_ids") or []
            self._drive_folders_box.setPlainText("\n".join(raw_f) if isinstance(raw_f, list) else str(raw_f))
            lbl_f = QLabel("Scoped Folder Links / IDs")
            lbl_f.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
            self._cfg_drawer_lay.addWidget(lbl_f)
            self._cfg_drawer_lay.addWidget(self._drive_folders_box)

            opt_row = QHBoxLayout()
            opt_row.setSpacing(12)
            hour_in = QLineEdit(str(cfg.get("sync_hour") or "08:00"))
            hour_in.setFixedWidth(90)
            mb_in = QLineEdit(str(cfg.get("max_file_mb") or 20))
            mb_in.setFixedWidth(72)
            sum_tg = ModernToggle(bool(cfg.get("summarise", True)))
            for t_txt, w_ctl in (("Daily Sync:", hour_in), ("Max MB:", mb_in), ("Summarise:", sum_tg)):
                tl = QLabel(t_txt)
                tl.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
                opt_row.addWidget(tl)
                opt_row.addWidget(w_ctl)
            opt_row.addStretch()
            self._cfg_drawer_lay.addLayout(opt_row)

            def _save_drive():
                try:
                    mb_val = float(mb_in.text().strip() or "20")
                except ValueError:
                    self._show_integ_status("Max MB must be a valid number.", False)
                    return
                ids = drive_sync.parse_folder_ids(self._drive_folders_box.toPlainText())
                config_manager.save_plugin_config("google_drive", {
                    "folder_ids": ids,
                    "sync_hour": hour_in.text().strip() or "08:00",
                    "max_file_mb": mb_val,
                    "summarise": sum_tg.isChecked(),
                })
                self._show_integ_status(f"Google Drive config saved ({len(ids)} folder(s)).", True)

            def _browse_drive_folders():
                self._show_integ_status("Fetching folders from your Google Drive…", True)

                def _bg():
                    try:
                        folders = integrations.drive_list_folders(max_results=20)
                        self._drive_folders_loaded.emit(folders, "")
                    except Exception as exc:
                        self._drive_folders_loaded.emit([], str(exc))

                threading.Thread(target=_bg, daemon=True).start()

            def _sync_drive():
                _save_drive()
                self._show_integ_status("Syncing Google Drive folders in background…", True)

                def _bg():
                    try:
                        res = drive_sync.sync()
                        c = res.get("counts", {})
                        self._integ_updated.emit(integrations.get_status("google_drive"))
                        self._integ_toast.emit(
                            f"Drive sync finished ({res.get('mode')}): "
                            f"{c.get('new', 0)} new, {c.get('modified', 0)} updated, {c.get('skipped', 0)} skipped.",
                            True,
                        )
                    except Exception as exc:
                        self._integ_updated.emit(integrations.get_status("google_drive"))
                        self._integ_toast.emit(f"Google Drive sync error: {exc}", False)

                threading.Thread(target=_bg, daemon=True).start()

            btn_row = QHBoxLayout()
            for lbl, style, fn in (
                ("Save Config", _btn_secondary(), _save_drive),
                ("Load Drive Folders", _btn_secondary(), _browse_drive_folders),
                ("Sync Now", _btn_primary(), _sync_drive),
                ("Test Connection", _btn_secondary(), lambda: self._start_test("google_drive")),
            ):
                b = QPushButton(lbl)
                b.setStyleSheet(style)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(fn)
                btn_row.addWidget(b)
            btn_row.addStretch()
            self._cfg_drawer_lay.addLayout(btn_row)
        else:
            btn_row = QHBoxLayout()
            conn_b = QPushButton("Connect / Re-authorize")
            conn_b.setStyleSheet(_btn_primary())
            conn_b.setCursor(Qt.CursorShape.PointingHandCursor)
            conn_b.clicked.connect(lambda _=False, idx=iid: self._start_connect(idx))

            test_b = QPushButton("Test Connection")
            test_b.setStyleSheet(_btn_secondary())
            test_b.setCursor(Qt.CursorShape.PointingHandCursor)
            test_b.clicked.connect(lambda _=False, idx=iid: self._start_test(idx))

            disc_b = QPushButton("Disconnect")
            disc_b.setStyleSheet(_btn_danger())
            disc_b.setCursor(Qt.CursorShape.PointingHandCursor)
            disc_b.clicked.connect(lambda _=False, idx=iid: self._start_disconnect(idx))

            btn_row.addWidget(conn_b)
            btn_row.addWidget(test_b)
            btn_row.addWidget(disc_b)
            btn_row.addStretch()
            self._cfg_drawer_lay.addLayout(btn_row)

    def _on_drive_folders_loaded(self, folders: list, err: str) -> None:
        if err:
            self._show_integ_status(f"Could not list Drive folders: {err}", False)
            return
        if not folders:
            self._show_integ_status("No folders found in your Google Drive.", False)
            return
        from core import drive_sync
        current_ids = drive_sync.parse_folder_ids(self._drive_folders_box.toPlainText())
        clean_ids = [f["id"] for f in folders[:5]]
        merged = list(dict.fromkeys(current_ids + clean_ids))
        self._drive_folders_box.setPlainText("\n".join(merged))
        self._show_integ_status(f"Loaded {len(folders)} folder(s) from Google Drive (top 5 added).", True)

    def _populate_whatsapp_drawer(self) -> None:
        cfg = config_manager.get_plugin_config("whatsapp")
        has_tok = integrations.get_status("whatsapp")["has_token"]

        def _field_row(label_txt: str, default_val: str, placeholder: str, secret: bool = False) -> QLineEdit:
            r = QHBoxLayout()
            r.setSpacing(12)
            l = QLabel(label_txt)
            l.setFixedWidth(190)
            l.setFont(QFont(UI_FONT, 9, QFont.Weight.DemiBold))
            l.setStyleSheet(f"color: {M['text_secondary']}; background: transparent; border: none;")
            inp = QLineEdit(default_val)
            inp.setPlaceholderText(placeholder)
            if secret:
                inp.setEchoMode(QLineEdit.EchoMode.Password)
            r.addWidget(l)
            r.addWidget(inp, stretch=1)
            self._cfg_drawer_lay.addLayout(r)
            return inp

        app_id_in = _field_row("Meta App ID", str(cfg.get("app_id") or ""), "e.g. 123456789012345")
        phone_id_in = _field_row("Business Phone Number ID *", str(cfg.get("phone_number_id") or ""), "Required from Meta WhatsApp API Setup")
        waba_in = _field_row("WhatsApp Business Account ID", str(cfg.get("waba_id") or ""), "Optional WABA ID")
        token_in = _field_row(
            "Permanent Access Token *",
            "",
            "Stored encrypted in vault — enter new token to update" if has_tok else "Required Meta System User Bearer Token",
            secret=True,
        )
        verify_in = _field_row(
            "Webhook Verify Token",
            "",
            "Leave blank to keep existing verify token" if has_tok else "Custom verify token for GET /webhooks/whatsapp",
            secret=True,
        )
        secret_in = _field_row(
            "Meta App Secret (HMAC)",
            "",
            "Optional — used to verify X-Hub-Signature-256",
            secret=True,
        )
        webhook_in = _field_row(
            "Webhook Callback URL",
            str(cfg.get("webhook_url") or "https://localhost:8001/webhooks/whatsapp"),
            "https://your-domain/webhooks/whatsapp",
        )
        def_phone_in = _field_row(
            "Default Recipient Phone",
            str(cfg.get("default_phone") or ""),
            "e.g. +917654212171",
        )

        btn_row = QHBoxLayout()
        save_b = QPushButton("Save Credentials")
        save_b.setStyleSheet(_btn_primary())
        save_b.setCursor(Qt.CursorShape.PointingHandCursor)

        def _save_wa():
            st = integrations.whatsapp_configure(
                app_id=app_id_in.text(),
                phone_number_id=phone_id_in.text(),
                waba_id=waba_in.text(),
                access_token=token_in.text(),
                verify_token=verify_in.text(),
                app_secret=secret_in.text(),
                webhook_url=webhook_in.text(),
                default_phone=def_phone_in.text(),
            )
            token_in.clear()
            verify_in.clear()
            secret_in.clear()
            self._apply_integration_status(st)
            self._show_integ_status(st.get("detail") or st.get("error") or st["state"], bool(st["configured"]))

        save_b.clicked.connect(_save_wa)

        test_b = QPushButton("Test Cloud API Connection")
        test_b.setStyleSheet(_btn_secondary())
        test_b.setCursor(Qt.CursorShape.PointingHandCursor)
        test_b.clicked.connect(lambda: (_save_wa(), self._start_test("whatsapp")))

        clear_b = QPushButton("Disconnect & Wipe Token")
        clear_b.setStyleSheet(_btn_danger())
        clear_b.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_b.clicked.connect(lambda: self._start_disconnect("whatsapp"))

        btn_row.addWidget(save_b)
        btn_row.addWidget(test_b)
        btn_row.addWidget(clear_b)
        btn_row.addStretch()
        self._cfg_drawer_lay.addLayout(btn_row)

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
        self._row(lay, "Persistent memory", "View, edit, or clear stored facts and indexed folders.", open_btn)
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
        self._row(lay, "Remote control", "Connect your phone or tablet over the local dashboard.", rem_btn)

        sc_btn = QPushButton("Create / Refresh Desktop Shortcut")
        sc_btn.setStyleSheet(_btn_secondary())
        sc_btn.setFixedWidth(240)
        sc_btn.clicked.connect(lambda: (
            self._cb["create_shortcut"]() if self._cb.get("create_shortcut") else None,
            status.setText("Desktop shortcut updated."),
        ))
        self._row(lay, "Desktop shortcut", "Install or repair the Jarvis.lnk launcher on your Desktop.", sc_btn)

        auto_btn = QPushButton("Toggle Auto-Start on Login")
        auto_btn.setStyleSheet(_btn_secondary())
        auto_btn.setFixedWidth(240)
        auto_btn.clicked.connect(lambda: self._cb["toggle_autostart"]() if self._cb.get("toggle_autostart") else None)
        self._row(lay, "Auto-start", "Launch JARVIS automatically when you sign in.", auto_btn)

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
        self._row(lay, "Assistant name", "Name displayed in the HUD header and spoken responses.", name_in)

        user_in = QLineEdit(config_manager.get_user_name())
        user_in.setFixedWidth(260)
        self._row(lay, "Your name", "How JARVIS addresses you.", user_in)

        voice_cb = QComboBox()
        voice_cb.addItems(["Kore", "Puck", "Charon", "Fenrir", "Aoede"])
        voice_cb.setCurrentText(config_manager.get_voice())
        voice_cb.setFixedSize(260, 36)
        voice_cb.setStyleSheet(_input_style())
        self._row(lay, "Voice profile", "Gemini Live voice used for spoken output.", voice_cb)

        think_tg = ModernToggle(config_manager.get_thinking_enabled())
        think_tg.toggled.connect(lambda v: config_manager.save_thinking_enabled(v))
        self._row(lay, "Extended thinking", "Allow deeper reasoning before answering complex queries.", think_tg)

        pro_tg = ModernToggle(config_manager.get_proactive_audio_enabled())
        pro_tg.toggled.connect(lambda v: config_manager.save_proactive_audio_enabled(v))
        self._row(lay, "Proactive audio", "Allow JARVIS to chime in when relevant context appears.", pro_tg)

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

    # ── 8. Software Updates ─────────────────────────────────────────────────
    def _page_updates(self) -> QWidget:
        from pathlib import Path
        from core import updater

        mgr = updater.UpdateManager("VERSION", "config/updater_state.json", b"")
        cur_ver = Path("VERSION").read_text(encoding="utf-8").strip() if Path("VERSION").exists() else "0.6.5"
        page, lay, status = self._page_shell(
            "Software Updates",
            f"Current version: v{cur_ver}  •  Channel: {mgr.state.get('channel', 'stable')}",
        )

        auto_chk = ModernToggle(bool(mgr.state.get("auto_check", True)))
        auto_chk.toggled.connect(lambda v: (mgr.state.__setitem__("auto_check", v), mgr._save_state()))
        self._row(lay, "Automatic update checks", "Check GitHub Releases in the background on startup.", auto_chk)

        auto_inst = ModernToggle(bool(mgr.state.get("auto_install", True)))
        auto_inst.toggled.connect(lambda v: (mgr.state.__setitem__("auto_install", v), mgr._save_state()))
        self._row(lay, "Automatic installation", "Stage and apply verified updates automatically when safe.", auto_inst)

        chk_btn = QPushButton("Check for Updates")
        chk_btn.setStyleSheet(_btn_primary())
        chk_btn.setFixedWidth(200)
        self._update_check_done.connect(status.setText)

        def _do_check() -> None:
            status.setText("Checking GitHub Releases...")
            def _bg() -> None:
                try:
                    res = updater.check_github_latest()
                    if res["status"] == "update_available":
                        self._update_check_done.emit(f"Update available: v{res['latest']} (installed: v{res['current']})")
                    else:
                        self._update_check_done.emit(f"You are on the latest version (v{res['current']}).")
                except Exception as exc:
                    self._update_check_done.emit(f"Update check failed: {exc}")
            threading.Thread(target=_bg, daemon=True).start()

        chk_btn.clicked.connect(_do_check)
        lay.addWidget(chk_btn)
        lay.addStretch(1)
        return page

"""Design tokens and QSS theme generator for Mark-LVII-Jarvis HUD."""
from __future__ import annotations

ACCENTS = {
    "cyan": "#22b8cf",
    "green": "#10b981",
    "amber": "#f59e0b",
}

TOKENS = {
    "bg_app": "#0c0e12",
    "bg_panel": "#111318",
    "bg_panel_solid": "#161920",
    "border": "#222630",
    "border_hover": "#303644",
    "ok": "#10b981",
    "warn": "#f59e0b",
    "danger": "#ef4444",
    "info": "#38bdf8",
    "text_primary": "#f1f5f9",
    "text_secondary": "#94a3b8",
    "text_muted": "#64748b",
    "radius_card": 10,
    "radius_ctrl": 8,
    "radius_pill": 999,
    "space": (4, 8, 12, 16, 24),
    "font_caption": 11,
    "font_body": 13,
    "font_title": 15,
    "font_clock": 22,
    "font_brand": 28,
    "motion_ms": 180,
    "pulse_ms": 1600,
}


def build_qss(accent_name: str = "cyan") -> str:
    accent = ACCENTS.get(accent_name, ACCENTS["cyan"])
    return f"""
    QMainWindow, QWidget#RootCentral {{
        background-color: {TOKENS['bg_app']};
        color: {TOKENS['text_primary']};
    }}
    QScrollBar:vertical {{
        width: 6px;
        background: transparent;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(0, 229, 255, 0.25);
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {accent};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """

"""Design tokens and QSS theme generator for Mark-LVII-Jarvis HUD."""
from __future__ import annotations

ACCENTS = {
    "cyan": "#7770EA",
    "green": "#22C55E",
    "amber": "#F59E0B",
}

TOKENS = {
    "bg_app": "#17191F",
    "bg_panel": "#1D2028",
    "bg_panel_solid": "#222630",
    "bg_elevated": "#292E38",
    "border": "#303642",
    "border_hover": "#383E49",
    "ok": "#22C55E",
    "warn": "#F59E0B",
    "danger": "#EF4444",
    "info": "#7770EA",
    "text_primary": "#F4F5F7",
    "text_secondary": "#B0B7C4",
    "text_muted": "#858E9C",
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
        background: rgba(119, 112, 234, 0.35);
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

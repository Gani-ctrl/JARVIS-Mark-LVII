"""Design tokens and QSS theme generator for Mark-LVII-Jarvis HUD."""
from __future__ import annotations

ACCENTS = {
    "cyan": "#00E5FF",
    "green": "#22E58B",
    "amber": "#FFB020",
}

TOKENS = {
    "bg_app": "#05080F",
    "bg_panel": "rgba(10, 18, 32, 0.72)",
    "bg_panel_solid": "#0A1220",
    "border": "rgba(0, 229, 255, 0.18)",
    "border_hover": "rgba(0, 229, 255, 0.45)",
    "ok": "#22E58B",
    "warn": "#FFB020",
    "danger": "#FF4D5E",
    "info": "#5AA9FF",
    "text_primary": "#E6F1FF",
    "text_secondary": "#9FB3C8",
    "text_muted": "#647A91",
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

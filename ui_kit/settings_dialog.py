"""Unified Settings Dialog for Mark-LVII-Jarvis."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QStackedWidget,
    QWidget, QLabel, QLineEdit, QPushButton, QComboBox, QScrollArea
)

from ui_kit.theme import TOKENS, ACCENTS
from ui_kit.components import GlassCard, GlowButton, ToggleSwitch


SECTIONS = [
    "General",
    "Engine & Providers",
    "Voice & Audio",
    "Appearance & Theme",
    "Safety",
    "Diagnostics",
    "What Can You Do?",
    "About",
]


class UnifiedSettingsDialog(QDialog):
    """Single clean settings window with sidebar, search, and live Apply."""

    def __init__(self, config_path: str = "config/api_keys.json", parent=None):
        super().__init__(parent)
        self._config_path = Path(config_path)
        self._cfg = self._load_cfg()
        self.setWindowTitle("Jarvis — Settings")
        self.resize(820, 560)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {TOKENS['bg_app']};
                color: {TOKENS['text_primary']};
            }}
            QLabel {{ color: {TOKENS['text_primary']}; }}
            QLineEdit, QComboBox {{
                background-color: {TOKENS['bg_panel_solid']};
                color: {TOKENS['text_primary']};
                border: 1px solid {TOKENS['border']};
                border-radius: {TOKENS['radius_ctrl']}px;
                padding: 6px 10px;
                font-size: 13px;
            }}
            QListWidget {{
                background-color: {TOKENS['bg_panel_solid']};
                border: 1px solid {TOKENS['border']};
                border-radius: {TOKENS['radius_card']}px;
                padding: 6px;
                font-size: 13px;
            }}
            QListWidget::item {{
                padding: 8px 12px;
                border-radius: 6px;
            }}
            QListWidget::item:selected {{
                background-color: rgba(0, 229, 255, 0.16);
                color: {ACCENTS['cyan']};
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Top search bar
        top = QHBoxLayout()
        title = QLabel("Settings")
        title.setFont(QFont("Sans", 18, QFont.Weight.Bold))
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search settings...")
        self._search.setFixedWidth(260)
        self._search.textChanged.connect(self._filter_sections)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self._search)
        root.addLayout(top)

        # Body: sidebar + stacked pages
        body = QHBoxLayout()
        body.setSpacing(16)
        self._sidebar = QListWidget()
        self._sidebar.setFixedWidth(200)
        self._sidebar.addItems(SECTIONS)
        self._sidebar.setCurrentRow(0)
        self._pages = QStackedWidget()
        self._sidebar.currentRowChanged.connect(self._pages.setCurrentIndex)
        body.addWidget(self._sidebar)
        body.addWidget(self._pages, stretch=1)
        root.addLayout(body, stretch=1)

        self._build_pages()

        # Footer: status + Reset + Apply + Close
        foot = QHBoxLayout()
        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet(f"color: {TOKENS['ok']}; font-size: 12px;")
        apply_btn = GlowButton("Apply", "primary")
        apply_btn.clicked.connect(self._save_cfg)
        close_btn = GlowButton("Close", "ghost")
        close_btn.clicked.connect(self.accept)
        foot.addWidget(self._status_lbl)
        foot.addStretch()
        foot.addWidget(apply_btn)
        foot.addWidget(close_btn)
        root.addLayout(foot)

    def _load_cfg(self) -> dict:
        if self._config_path.exists():
            try:
                return json.loads(self._config_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save_cfg(self) -> None:
        self._cfg["llm_provider"] = self._mode_combo.currentText().lower()
        self._cfg["ollama_model"] = self._ollama_model.text().strip() or "qwen2.5:3b"
        if self._gemini_key.text().strip():
            self._cfg["gemini_api_key"] = self._gemini_key.text().strip()
        self._cfg["startup_briefing"] = self._brief_sw.isChecked()
        self._cfg["reduce_motion"] = self._motion_sw.isChecked()
        self._cfg["confirm_shell"] = self._safety_sw.isChecked()
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        self._config_path.write_text(json.dumps(self._cfg, indent=2), encoding="utf-8")
        self._status_lbl.setText("Settings saved")

    def _filter_sections(self, text: str) -> None:
        q = text.strip().lower()
        for i in range(self._sidebar.count()):
            item = self._sidebar.item(i)
            item.setHidden(bool(q) and q not in item.text().lower())

    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QScrollArea.Shape.NoFrame)
        sa.setWidget(widget)
        return sa

    def _build_pages(self) -> None:
        # 1. General
        gen = QWidget()
        gl = QVBoxLayout(gen)
        gl.setSpacing(12)
        c1 = GlassCard("Startup & Behavior")
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Startup briefing — speak a quick summary when Jarvis opens"))
        row1.addStretch()
        self._brief_sw = ToggleSwitch(bool(self._cfg.get("startup_briefing", False)))
        row1.addWidget(self._brief_sw)
        c1.root.addLayout(row1)
        gl.addWidget(c1)
        gl.addStretch()
        self._pages.addWidget(self._wrap_scroll(gen))

        # 2. Engine & Providers
        eng = QWidget()
        el = QVBoxLayout(eng)
        el.setSpacing(12)
        mode_card = GlassCard("AI Mode")
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel("Active provider"))
        mrow.addStretch()
        self._mode_combo = QComboBox()
        self._mode_combo.addItems(["Gemini", "Ollama"])
        if str(self._cfg.get("llm_provider", "")).lower() == "ollama":
            self._mode_combo.setCurrentText("Ollama")
        mrow.addWidget(self._mode_combo)
        mode_card.root.addLayout(mrow)
        el.addWidget(mode_card)

        on_card = GlassCard("Online (Gemini)")
        self._gemini_key = QLineEdit(self._cfg.get("gemini_api_key", ""))
        self._gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._gemini_key.setPlaceholderText("Paste Gemini API key (masked)")
        eye_btn = GlowButton("Show", "ghost")
        eye_btn.clicked.connect(lambda: self._gemini_key.setEchoMode(
            QLineEdit.EchoMode.Normal if self._gemini_key.echoMode() == QLineEdit.EchoMode.Password else QLineEdit.EchoMode.Password
        ))
        kr = QHBoxLayout()
        kr.addWidget(self._gemini_key)
        kr.addWidget(eye_btn)
        on_card.root.addLayout(kr)
        el.addWidget(on_card)

        off_card = GlassCard("On my computer (Offline Ollama)")
        self._ollama_model = QLineEdit(self._cfg.get("ollama_model", "qwen2.5:3b"))
        test_btn = GlowButton("Test Ollama", "primary")
        self._ollama_status = QLabel("Click Test Ollama to check local server")
        self._ollama_status.setStyleSheet(f"color: {TOKENS['text_secondary']}; font-size: 12px;")
        def _test_ollama():
            from providers.llm_ollama import check_ollama_health
            ok, models = check_ollama_health()
            if ok:
                self._ollama_status.setText(f"Ready — {len(models)} model(s): {', '.join(models) or 'none pulled'}")
                self._ollama_status.setStyleSheet(f"color: {TOKENS['ok']}; font-size: 12px;")
            else:
                self._ollama_status.setText("Ollama not reachable at http://127.0.0.1:11434")
                self._ollama_status.setStyleSheet(f"color: {TOKENS['danger']}; font-size: 12px;")
        test_btn.clicked.connect(_test_ollama)
        off_card.root.addWidget(self._ollama_model)
        off_card.root.addWidget(test_btn)
        off_card.root.addWidget(self._ollama_status)
        el.addWidget(off_card)
        el.addStretch()
        self._pages.addWidget(self._wrap_scroll(eng))

        # 3. Voice & Audio
        va = QWidget()
        vl = QVBoxLayout(va)
        vc = GlassCard("Voice & Audio")
        vl.addWidget(vc)
        vc.root.addWidget(QLabel("Whisper STT and Piper TTS are bundled for offline use."))
        vl.addStretch()
        self._pages.addWidget(self._wrap_scroll(va))

        # 4. Appearance & Theme
        ap = QWidget()
        al = QVBoxLayout(ap)
        ac = GlassCard("Motion & Accessibility")
        mr = QHBoxLayout()
        mr.addWidget(QLabel("Reduce motion — disable pulsing animations"))
        mr.addStretch()
        self._motion_sw = ToggleSwitch(bool(self._cfg.get("reduce_motion", False)))
        mr.addWidget(self._motion_sw)
        ac.root.addLayout(mr)
        al.addWidget(ac)
        al.addStretch()
        self._pages.addWidget(self._wrap_scroll(ap))

        # 5. Safety
        sf = QWidget()
        sl = QVBoxLayout(sf)
        sc = GlassCard("Permissions & Confirmation Gates")
        sr = QHBoxLayout()
        sr.addWidget(QLabel("Ask before running shell commands or deleting files"))
        sr.addStretch()
        self._safety_sw = ToggleSwitch(bool(self._cfg.get("confirm_shell", True)))
        sr.addWidget(self._safety_sw)
        sc.root.addLayout(sr)
        sl.addWidget(sc)
        sl.addStretch()
        self._pages.addWidget(self._wrap_scroll(sf))

        # 6. Diagnostics
        dg = QWidget()
        dl = QVBoxLayout(dg)
        dc = GlassCard("System Diagnostics")
        free_gb = shutil.disk_usage(".").free / (1024 ** 3)
        dc.root.addWidget(QLabel(f"Disk space free: {free_gb:.1f} GB"))
        dl.addWidget(dc)
        dl.addStretch()
        self._pages.addWidget(self._wrap_scroll(dg))

        # 7. What Can You Do?
        wc = QWidget()
        wcl = QVBoxLayout(wc)
        wcc = GlassCard("What Can Jarvis Do?")
        caps = QLabel(
            "• <b>Voice & Chat</b>: Natural conversation via Gemini Live or offline Ollama<br>"
            "• <b>Apps & System</b>: Open/close apps, volume, mute, brightness, system stats<br>"
            "• <b>Web & YouTube</b>: Search the web, play/summarize YouTube videos<br>"
            "• <b>Files & Code</b>: Read/process files, coding helper, dev agent<br>"
            "• <b>Productivity</b>: Reminders, routines, weather, flight finder, RAG search<br>"
            "• <b>Plugins</b>: Gmail, Google Calendar, WhatsApp, Gesture Studio<br>"
            "• <b>Shortcuts</b>: <code>F4</code> Mute/Unmute · <code>F11</code> Fullscreen · <code>Esc</code> Interrupt"
        )
        caps.setWordWrap(True)
        wcc.root.addWidget(caps)
        wcl.addWidget(wcc)
        wcl.addStretch()
        self._pages.addWidget(self._wrap_scroll(wc))

        # 8. About
        ab = QWidget()
        abl = QVBoxLayout(ab)
        abc = GlassCard("Mark-LVII-Jarvis")
        abc.root.addWidget(QLabel(
            "Made by Mohit Raj · Based on Mark-LVII by FatihMakes (CC BY-NC 4.0).\n"
            "Free and non-commercial software."
        ))
        abl.addWidget(abc)
        abl.addStretch()
        self._pages.addWidget(self._wrap_scroll(ab))

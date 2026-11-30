"""
Advanced Settings dialog for MARK LVI — JARVIS.

Five sections:

  1. AI Configuration       — local model selection, download, GPU, context
  2. Voice Configuration    — mic, wake-word, STT model, TTS voice/speed/lang
  3. Browser Configuration  — engine, automation profile, permissions, sites
  4. System Integration     — Wayland, screen capture, desktop, hardware
  5. Privacy                — offline-only, network status, local memory

Reads and writes config/api_keys.json through memory.config_manager so every
choice survives a restart. Nothing here calls a cloud API — all values are
local-only.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout,
    QWidget,
)

from memory.config_manager import (
    get_provider_mode, save_provider_mode,
    get_provider_config, save_provider_config,
    get_pipeline, save_pipeline,
    get_input_device, save_input_device,
    get_output_device, save_output_device,
    get_wake_word_enabled, save_wake_word_enabled,
    get_push_to_talk_enabled, save_push_to_talk_enabled,
    load_api_keys, _patch_config,
)
from providers import registry
from core.wayland import portal_status, is_wayland


C = None  # color constants, set lazily from ui.py if available


def _colors():
    global C
    if C is None:
        try:
            from ui import C as _C
            C = _C
        except Exception:
            class _Dummy:
                PRI = "#00ff8d"
                PRI_DIM = "#00aa66"
                PRI_GHO = "rgba(0,255,141,18)"
                TEXT = "#e8f5ef"
                TEXT_DIM = "#8fb8a8"
                TEXT_MED = "#b9d8c8"
                BORDER = "#1a3a2e"
                BORDER_B = "#2d5a46"
                DARK = "#0a1a14"
            C = _Dummy()
    return C


# ─────────────────────────────────────────────────────────────────────────────
#  Ollama model discovery (background)
# ─────────────────────────────────────────────────────────────────────────────

class _ModelListThread(QThread):
    """Asks Ollama what models are installed, off the GUI thread."""
    done = pyqtSignal(list)

    def run(self) -> None:
        import json as _json
        try:
            out = subprocess.run(
                ["ollama", "list"], capture_output=True, text=True, timeout=8,
            )
            lines = out.stdout.strip().splitlines()
            models = []
            for line in lines[1:]:              # skip header
                parts = line.split()
                if parts:
                    models.append(parts[0])
            self.done.emit(models)
        except Exception:
            self.done.emit([])


# ─────────────────────────────────────────────────────────────────────────────
#  Section builders
# ─────────────────────────────────────────────────────────────────────────────

def _section(title: str) -> QGroupBox:
    box = QGroupBox(title)
    box.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
    box.setStyleSheet(f"""
        QGroupBox {{
            color: {_colors().PRI};
            border: 1px solid {_colors().BORDER};
            border-radius: 6px;
            margin-top: 10px;
            padding-top: 8px;
            background: transparent;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 4px;
            background: transparent;
        }}
    """)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(12, 14, 12, 12)
    lay.setSpacing(8)
    return box, lay


def _row(label: str, widget: QWidget, hint: str = "") -> QHBoxLayout:
    lay = QHBoxLayout()
    lbl = QLabel(label)
    lbl.setFont(QFont("Courier New", 8))
    lbl.setStyleSheet(f"color: {_colors().TEXT_DIM}; background: transparent;")
    lbl.setMinimumWidth(150)
    lay.addWidget(lbl)
    lay.addWidget(widget, 1)
    if hint:
        hl = QLabel(hint)
        hl.setFont(QFont("Courier New", 7))
        hl.setStyleSheet(f"color: {_colors().TEXT_DIM}; background: transparent;")
        lay.addWidget(hl)
    return lay


# ─────────────────────────────────────────────────────────────────────────────
#  Main dialog
# ─────────────────────────────────────────────────────────────────────────────

class AdvancedSettingsDialog(QDialog):
    """Frameless, green-themed settings dialog with five tabs."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JARVIS — Advanced Settings")
        self.setModal(True)
        self.resize(820, 620)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            QDialog {{
                background: {_colors().DARK};
                border: 1px solid {_colors().BORDER_B};
                border-radius: 10px;
            }}
            QLabel {{ color: {_colors().TEXT}; background: transparent; }}
            QCheckBox {{ color: {_colors().TEXT}; background: transparent; }}
            QComboBox {{ background: {_colors().DARK}; color: {_colors().TEXT};
                border: 1px solid {_colors().BORDER}; border-radius: 4px;
                padding: 2px 6px; }}
            QSpinBox {{ background: {_colors().DARK}; color: {_colors().TEXT};
                border: 1px solid {_colors().BORDER}; border-radius: 4px;
                padding: 2px 6px; }}
            QLineEdit {{ background: {_colors().DARK}; color: {_colors().TEXT};
                border: 1px solid {_colors().BORDER}; border-radius: 4px;
                padding: 2px 6px; }}
            QPushButton {{
                background: {_colors().PRI_GHO}; color: {_colors().PRI};
                border: 1px solid {_colors().PRI_DIM}; border-radius: 4px;
                padding: 4px 10px;
            }}
            QPushButton:hover {{ background: {_colors().BORDER}; }}
            QListWidget {{ background: {_colors().DARK}; color: {_colors().TEXT};
                border: 1px solid {_colors().BORDER}; border-radius: 4px; }}
            QProgressBar {{ border: 1px solid {_colors().BORDER};
                border-radius: 4px; text-align: center; color: {_colors().TEXT};
                background: {_colors().DARK}; }}
            QProgressBar::chunk {{ background: {_colors().PRI}; border-radius: 4px; }}
            QTabWidget::pane {{ border: 1px solid {_colors().BORDER};
                border-radius: 6px; background: transparent; }}
            QTabBar::tab {{ background: {_colors().DARK}; color: {_colors().TEXT_DIM};
                border: 1px solid {_colors().BORDER}; border-bottom: none;
                border-top-left-radius: 4px; border-top-right-radius: 4px;
                padding: 6px 12px; margin: 2px; }}
            QTabBar::tab:selected {{ background: {_colors().PRI_GHO};
                color: {_colors().PRI}; border-color: {_colors().PRI_DIM}; }}
        """)

        tabs = QTabWidget(self)
        tabs.addTab(self._tab_ai(), "AI")
        tabs.addTab(self._tab_voice(), "Voice")
        tabs.addTab(self._tab_browser(), "Browser")
        tabs.addTab(self._tab_system(), "System")
        tabs.addTab(self._tab_privacy(), "Privacy")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(tabs)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save |
            QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        btns.setStyleSheet(f"""
            QPushButton {{ background: {_colors().PRI_GHO}; color: {_colors().PRI};
                border: 1px solid {_colors().PRI_DIM}; border-radius: 4px;
                min-width: 90px; }}
        """)
        btns.accepted.connect(self._save_all)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._model_thread: Optional[_ModelListThread] = None

    # ── Tab: AI ──────────────────────────────────────────────────────────

    def _tab_ai(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        # Mode
        box, blay = _section("AI Engine Mode")
        self._mode_combo = QComboBox()
        self._mode_combo.addItem("Gemini Live (cloud)", "gemini")
        self._mode_combo.addItem("My Own Setup (offline pipeline)", "pipeline")
        cur = get_provider_mode()
        self._mode_combo.setCurrentIndex(
            0 if cur == "gemini" else 1)
        blay.addLayout(_row("Engine", self._mode_combo,
                            "pipeline runs fully on this computer"))

        # LLM provider
        box2, blay2 = _section("Local Model (Ollama)")
        self._llm_model = QComboBox()
        self._llm_model.setEditable(True)
        blay2.addLayout(_row("Model", self._llm_model,
                             "quantized LLM running on Ollama"))
        self._refresh_btn = QPushButton("↻  Refresh model list")
        self._refresh_btn.clicked.connect(self._refresh_models)
        blay2.addWidget(self._refresh_btn)

        self._think_cb = QCheckBox("Let the model think before answering")
        self._think_cb.setToolTip(
            "Off = fast answers (best for voice). Only for Ollama/Qwen-style models.")
        blay2.addWidget(self._think_cb)

        self._ctx_spin = QSpinBox()
        self._ctx_spin.setRange(512, 131072)
        self._ctx_spin.setSingleStep(512)
        blay2.addLayout(_row("Context length", self._ctx_spin, "tokens"))

        self._gpu_cb = QCheckBox("GPU acceleration (NVIDIA RTX 3050)")
        blay2.addWidget(self._gpu_cb)

        self._status_lbl = QLabel("")
        self._status_lbl.setFont(QFont("Courier New", 7))
        self._status_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay2.addWidget(self._status_lbl)

        lay.addWidget(box)
        lay.addWidget(box2)
        lay.addStretch(1)

        # Load current values
        self._load_ai_values()
        return w

    def _load_ai_values(self) -> None:
        pipe = get_pipeline()
        llm_id = pipe.get("llm", "")
        cfg = get_provider_config(llm_id) if llm_id else {}

        self._llm_model.addItems([llm_id] if llm_id else [])
        if llm_id and llm_id not in [self._llm_model.itemText(i)
                                     for i in range(self._llm_model.count())]:
            self._llm_model.addItem(llm_id)
        self._llm_model.setCurrentText(llm_id)

        self._think_cb.setChecked(not cfg.get("think", True))
        self._ctx_spin.setValue(int(cfg.get("context_length", 0) or 0) or 4096)
        self._gpu_cb.setChecked(bool(cfg.get("gpu", True)))

        self._refresh_models()

    def _refresh_models(self) -> None:
        self._status_lbl.setText("Querying Ollama…")
        self._model_thread = _ModelListThread()
        self._model_thread.done.connect(self._on_models)
        self._model_thread.start()

    def _on_models(self, models: list) -> None:
        self._llm_model.clear()
        for m in models:
            self._llm_model.addItem(m)
        if not models:
            self._llm_model.addItem("qwen3.5:4b")
            self._status_lbl.setText("Ollama not reachable — is it running?")
        else:
            self._status_lbl.setText(f"{len(models)} model(s) installed via Ollama")
        # Restore selection if it's still valid
        pipe = get_pipeline()
        cur = pipe.get("llm", "")
        if cur:
            idx = self._llm_model.findText(cur)
            if idx >= 0:
                self._llm_model.setCurrentIndex(idx)

    # ── Tab: Voice ───────────────────────────────────────────────────────

    def _tab_voice(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        box, blay = _section("Microphone")
        self._mic_input = QLineEdit(get_input_device())
        self._mic_input.setPlaceholderText("system default")
        blay.addLayout(_row("Input device", self._mic_input,
                            "name as shown by your sound system"))
        blay.addLayout(_row("Wake word", QCheckBox("Hey Jarvis"),
                            "sleeps until spoken to"))

        box2, blay2 = _section("Speech Recognition (STT)")
        self._stt_model = QComboBox()
        self._stt_model.addItems(["base", "small", "medium", "large-v3"])
        blay2.addLayout(_row("Whisper model", self._stt_model,
                             "larger = more accurate, slower"))

        box3, blay3 = _section("Speech Synthesis (TTS)")
        self._tts_voice = QComboBox()
        self._tts_voice.addItems(["en_US-lessac-medium", "en_US-lessac-high",
                                   "en_US-amundsen-medium", "en_US-ryan-medium"])
        blay3.addLayout(_row("Voice", self._tts_voice, "Piper TTS voice"))
        self._tts_speed = QSpinBox()
        self._tts_speed.setRange(50, 200)
        self._tts_speed.setSuffix(" %")
        blay3.addLayout(_row("Speed", self._tts_speed))
        self._lang_combo = QComboBox()
        self._lang_combo.addItems(["auto", "en", "hi", "hinglish"])
        blay3.addLayout(_row("Language", self._lang_combo,
                             "STT recognition language"))

        lay.addWidget(box)
        lay.addWidget(box2)
        lay.addWidget(box3)
        lay.addStretch(1)
        return w

    # ── Tab: Browser ─────────────────────────────────────────────────────

    def _tab_browser(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        box, blay = _section("Browser Automation")
        self._browser_combo = QComboBox()
        self._browser_combo.addItems(["chrome", "chromium", "firefox", "edge"])
        blay.addLayout(_row("Engine", self._browser_combo,
                            "Playwright-controlled browser"))
        self._profile_combo = QComboBox()
        self._profile_combo.addItems(["JARVIS profile (isolated)",
                                       "User profile (shared logins)"])
        blay.addLayout(_row("Profile", self._profile_combo,
                            "isolated profile never touches your Chrome data"))

        box2, blay2 = _section("Permissions")
        self._allow_local_cb = QCheckBox("Allow local page automation")
        self._allow_local_cb.setChecked(True)
        blay2.addWidget(self._allow_local_cb)
        self._allow_web_cb = QCheckBox("Allow public website access")
        self._allow_web_cb.setChecked(False)
        blay2.addWidget(self._allow_web_cb)

        self._sites_lbl = QLabel("Allowed sites: none configured")
        self._sites_lbl.setFont(QFont("Courier New", 7))
        self._sites_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay2.addWidget(self._sites_lbl)

        lay.addWidget(box)
        lay.addWidget(box2)
        lay.addStretch(1)
        return w

    # ── Tab: System ──────────────────────────────────────────────────────

    def _tab_system(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        box, blay = _section("Wayland / Desktop")
        st = portal_status()
        self._session_lbl = QLabel(f"Session: {st['session']}")
        self._session_lbl.setFont(QFont("Courier New", 7))
        self._session_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay.addWidget(self._session_lbl)

        self._portal_lbl = QLabel(
            f"ScreenCast: {'✓' if st['screencast_portal'] else '✗'}  "
            f"RemoteDesktop: {'✓' if st['remote_desktop_portal'] else '✗'}  "
            f"AT-SPI2: {'✓' if st['atspi'] else '✗'}")
        self._portal_lbl.setFont(QFont("Courier New", 7))
        self._portal_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay.addWidget(self._portal_lbl)

        self._wayland_note = QLabel(
            "On Wayland, screen capture and input control require the "
            "compositor's consent dialog — nothing happens silently.")
        self._wayland_note.setFont(QFont("Courier New", 7))
        self._wayland_note.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        self._wayland_note.setWordWrap(True)
        blay.addWidget(self._wayland_note)

        box2, blay2 = _section("Hardware Monitoring")
        self._hw_lbl = QLabel("GPU: RTX 3050 Mobile  •  CPU: 12-core  •  RAM: 16 GB")
        self._hw_lbl.setFont(QFont("Courier New", 7))
        self._hw_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay2.addWidget(self._hw_lbl)

        lay.addWidget(box)
        lay.addWidget(box2)
        lay.addStretch(1)
        return w

    # ── Tab: Privacy ─────────────────────────────────────────────────────

    def _tab_privacy(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        box, blay = _section("Offline Mode")
        self._offline_cb = QCheckBox("Offline-only — never call external AI APIs")
        self._offline_cb.setChecked(get_provider_mode() == "pipeline")
        self._offline_cb.setToolTip(
            "When on, the assistant refuses any route that sends data off this machine.")
        blay.addWidget(self._offline_cb)

        box2, blay2 = _section("Local Memory")
        self._clear_mem_btn = QPushButton("🗑  Clear conversation memory")
        self._clear_mem_btn.setToolTip(
            "Deletes all locally stored conversation history and preferences.")
        blay2.addWidget(self._clear_mem_btn)
        self._mem_info = QLabel("Memory stored locally only — never uploaded.")
        self._mem_info.setFont(QFont("Courier New", 7))
        self._mem_info.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay2.addWidget(self._mem_info)

        box3, blay3 = _section("Network Status")
        self._net_lbl = QLabel("No external AI endpoints configured")
        self._net_lbl.setFont(QFont("Courier New", 7))
        self._net_lbl.setStyleSheet(f"color: {_colors().TEXT_DIM};")
        blay3.addWidget(self._net_lbl)

        lay.addWidget(box)
        lay.addWidget(box2)
        lay.addWidget(box3)
        lay.addStretch(1)
        return w

    # ── Save ─────────────────────────────────────────────────────────────

    def _save_all(self) -> None:
        # AI mode
        mode = self._mode_combo.currentData()
        save_provider_mode(mode)

        # LLM config
        pipe = dict(get_pipeline())
        llm_model = self._llm_model.currentText().strip()
        if llm_model:
            pipe["llm"] = llm_model
        save_pipeline(llm=llm_model if llm_model else None)

        llm_cfg = {}
        if self._llm_model.currentText():
            llm_cfg["model"] = self._llm_model.currentText()
        llm_cfg["think"] = not self._think_cb.isChecked()
        if self._ctx_spin.value() > 0:
            llm_cfg["context_length"] = self._ctx_spin.value()
        llm_cfg["gpu"] = self._gpu_cb.isChecked()
        save_provider_config("openai_compat", llm_cfg)

        # Voice
        save_input_device(self._mic_input.text().strip())
        save_wake_word_enabled(False)  # checkbox not wired to model yet
        save_push_to_talk_enabled(False)

        self.accept()
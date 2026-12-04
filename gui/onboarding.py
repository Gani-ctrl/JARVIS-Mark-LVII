"""First-run JARVIS onboarding wizard for Mark-LVII-Jarvis.

4-screen Untitled-UI-aligned setup flow:
  1. Welcome (logo, explanation, Get Started / Skip into Limited Mode)
  2. Connect Your Gemini AI (masked key input, Show/Hide, Paste, Get API Key link)
  3. Live Gemini API Verification (Verifying / Connected Successfully / typed error states)
  4. JARVIS IS READY (animated completion badge, Launch JARVIS)
"""

from __future__ import annotations

import math
import threading

from PyQt6.QtCore import Qt, QRectF, QSize, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDesktopServices, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.paths import resource_path
from gui.icons import svg_icon, svg_pixmap
from memory import config_manager

UI_FONT = "Segoe UI"
AI_STUDIO_URL = "https://aistudio.google.com/apikey"


def _load_logo_pixmap(size: int = 88) -> QPixmap:
    for rel in ("assets/icons/jarvis-256.png", "config/jarvis-256.png", "assets/icons/jarvis-128.png"):
        p = resource_path(rel)
        if p.exists():
            px = QPixmap(str(p))
            if not px.isNull():
                return px.scaled(
                    size,
                    size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
    return svg_pixmap("bot", "#7770EA", size)


class _ReadyPulseBadge(QWidget):
    """Smooth animated activation ring shown on the 'JARVIS IS READY' screen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(108, 108)
        self._phase = 0.0
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._step)
        self._tmr.start(30)

    def _step(self) -> None:
        if self.isVisible():
            self._phase = (self._phase + 0.08) % (2.0 * math.pi)
            self.update()

    def stop(self) -> None:
        self._tmr.stop()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        pulse = 0.5 + 0.5 * math.sin(self._phase)

        outer_r = 40.0 + pulse * 8.0
        p.setPen(QPen(QColor(34, 197, 94, int(90 + 70 * (1.0 - pulse))), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2))

        inner_r = 31.0
        p.setPen(QPen(QColor("#22C55E"), 2.0))
        p.setBrush(QBrush(QColor(34, 197, 94, 34)))
        p.drawEllipse(QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2))

        ck = svg_pixmap("check", "#4ADE80", 30)
        p.drawPixmap(int(cx - 15), int(cy - 15), ck)
        p.end()


class OnboardingWizard(QDialog):
    """Clean 4-step first-run onboarding modal with real Gemini verification."""

    completed = pyqtSignal(bool)  # True if Gemini API key verified & saved, False if skipped

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JARVIS — Initial Setup")
        self.setModal(True)
        self.setFixedSize(560, 490)
        self._verified_key: str = ""
        self._verifying = False

        self.setStyleSheet(f"""
            QDialog {{
                background: #17191F;
                color: #F4F5F7;
                font-family: '{UI_FONT}';
            }}
            QLabel {{
                color: #F4F5F7;
                background: transparent;
            }}
            QLineEdit {{
                background: #1A1D24;
                color: #F4F5F7;
                border: 1px solid #383E49;
                border-radius: 8px;
                padding: 9px 12px;
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border: 1px solid #7770EA;
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, stretch=1)

        self._stack.addWidget(self._build_welcome_page())
        self._stack.addWidget(self._build_key_page())
        self._stack.addWidget(self._build_ready_page())

        self._verify_sig.connect(self._on_verify_result)

    _verify_sig = pyqtSignal(str, bool, str, str)  # status_label, ok, detail, key

    def _btn_pri(self) -> str:
        return (
            "QPushButton { background: #7770EA; color: #FFFFFF; border: none; border-radius: 8px; "
            "padding: 9px 18px; font-size: 13px; font-weight: 600; }"
            "QPushButton:hover { background: #8A84F2; }"
            "QPushButton:disabled { background: #292E38; color: #858E9C; }"
        )

    def _btn_sec(self) -> str:
        return (
            "QPushButton { background: #292E38; color: #F4F5F7; border: 1px solid #383E49; "
            "border-radius: 8px; padding: 8px 14px; font-size: 12px; font-weight: 500; }"
            "QPushButton:hover { background: #333946; border-color: #4A5262; }"
        )

    # ── Screen 1: Welcome ──────────────────────────────────────────────────────
    def _build_welcome_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(38, 34, 38, 28)
        lay.setSpacing(12)

        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(_load_logo_pixmap(88))
        lay.addWidget(logo)

        title = QLabel("WELCOME TO JARVIS")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont(UI_FONT, 19, QFont.Weight.Bold))
        lay.addWidget(title)

        sub = QLabel("Your personal AI assistant is ready to be configured.")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setFont(QFont(UI_FONT, 11))
        sub.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(sub)

        card = QFrame()
        card.setStyleSheet(
            "background: #222630; border: 1px solid #383E49; border-radius: 10px;"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(8)
        for line in (
            "1. Connect your own Google Gemini API key from Google AI Studio.",
            f"2. Your key is encrypted locally via {config_manager.gemini_vault_backend()} for this Windows user.",
            "3. Preferences, memory, and credentials stay in your Windows user profile across updates.",
        ):
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            lbl.setFont(QFont(UI_FONT, 9))
            lbl.setStyleSheet("color: #B0B7C4; border: none;")
            cl.addWidget(lbl)
        lay.addSpacing(4)
        lay.addWidget(card)
        lay.addStretch()

        btn_row = QHBoxLayout()
        skip_btn = QPushButton("Skip for now (Limited Mode)")
        skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        skip_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #858E9C; border: none; font-size: 12px; }"
            "QPushButton:hover { color: #F4F5F7; }"
        )
        skip_btn.clicked.connect(self._skip)

        start_btn = QPushButton("Get Started")
        start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        start_btn.setStyleSheet(self._btn_pri())
        start_btn.clicked.connect(lambda: self._stack.setCurrentIndex(1))

        btn_row.addWidget(skip_btn)
        btn_row.addStretch()
        btn_row.addWidget(start_btn)
        lay.addLayout(btn_row)
        return w

    # ── Screen 2 & 3: Gemini API Key + Live Verification ──────────────────────
    def _build_key_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(36, 28, 36, 28)
        lay.setSpacing(12)

        top = QHBoxLayout()
        sm_logo = QLabel()
        sm_logo.setPixmap(_load_logo_pixmap(32))
        hdr = QLabel("Connect Your Gemini AI")
        hdr.setFont(QFont(UI_FONT, 16, QFont.Weight.Bold))
        top.addWidget(sm_logo)
        top.addSpacing(10)
        top.addWidget(hdr)
        top.addStretch()
        lay.addLayout(top)

        desc = QLabel(
            "Enter your Gemini API key to activate the AI conversation engine and "
            "intelligent assistant features. Your key belongs only to you and stays local."
        )
        desc.setWordWrap(True)
        desc.setFont(QFont(UI_FONT, 10))
        desc.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(desc)

        link_card = QFrame()
        link_card.setStyleSheet(
            "background: #222630; border: 1px solid #383E49; border-radius: 10px;"
        )
        ll = QHBoxLayout(link_card)
        ll.setContentsMargins(14, 10, 14, 10)
        ltxt = QLabel("Need a free or paid API key? Generate one in Google AI Studio:")
        ltxt.setWordWrap(True)
        ltxt.setFont(QFont(UI_FONT, 9))
        ltxt.setStyleSheet("color: #B0B7C4; border: none;")
        get_btn = QPushButton("  Get API Key")
        get_btn.setIcon(svg_icon("external-link", "#FFFFFF", 13))
        get_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        get_btn.setStyleSheet(self._btn_sec())
        get_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(AI_STUDIO_URL)))
        ll.addWidget(ltxt, stretch=1)
        ll.addWidget(get_btn)
        lay.addWidget(link_card)

        lbl_k = QLabel("Gemini API Key")
        lbl_k.setFont(QFont(UI_FONT, 9, QFont.Weight.DemiBold))
        lbl_k.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(lbl_k)

        inp_row = QHBoxLayout()
        inp_row.setSpacing(8)
        self._key_in = QLineEdit()
        self._key_in.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_in.setPlaceholderText("Paste your AIza… Gemini API key")
        self._key_in.returnPressed.connect(self._verify_clicked)

        self._eye_btn = QPushButton("Show")
        self._eye_btn.setFixedWidth(64)
        self._eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._eye_btn.setStyleSheet(self._btn_sec())
        self._eye_btn.clicked.connect(self._toggle_eye)

        paste_btn = QPushButton("Paste")
        paste_btn.setFixedWidth(68)
        paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        paste_btn.setStyleSheet(self._btn_sec())
        paste_btn.clicked.connect(self._paste_key)

        inp_row.addWidget(self._key_in, stretch=1)
        inp_row.addWidget(self._eye_btn)
        inp_row.addWidget(paste_btn)
        lay.addLayout(inp_row)

        self._status_box = QFrame()
        self._status_box.setStyleSheet(
            "background: #1D2028; border: 1px solid #303642; border-radius: 9px;"
        )
        sb_lay = QVBoxLayout(self._status_box)
        sb_lay.setContentsMargins(14, 10, 14, 10)
        sb_lay.setSpacing(3)
        self._state_lbl = QLabel("Not verified yet")
        self._state_lbl.setFont(QFont(UI_FONT, 10, QFont.Weight.DemiBold))
        self._state_lbl.setStyleSheet("color: #858E9C; border: none;")
        self._detail_lbl = QLabel(f"Official page: {AI_STUDIO_URL}")
        self._detail_lbl.setWordWrap(True)
        self._detail_lbl.setFont(QFont(UI_FONT, 9))
        self._detail_lbl.setStyleSheet("color: #858E9C; border: none;")
        sb_lay.addWidget(self._state_lbl)
        sb_lay.addWidget(self._detail_lbl)
        lay.addWidget(self._status_box)

        lay.addStretch()

        foot = QHBoxLayout()
        back_btn = QPushButton("Back")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setStyleSheet(self._btn_sec())
        back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))

        self._verify_btn = QPushButton("Verify Connection")
        self._verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._verify_btn.setStyleSheet(self._btn_pri())
        self._verify_btn.clicked.connect(self._verify_clicked)

        foot.addWidget(back_btn)
        foot.addStretch()
        foot.addWidget(self._verify_btn)
        lay.addLayout(foot)
        return w

    # ── Screen 4: Complete Setup ──────────────────────────────────────────────
    def _build_ready_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(38, 36, 38, 28)
        lay.setSpacing(12)
        lay.addStretch()

        self._pulse = _ReadyPulseBadge()
        lay.addWidget(self._pulse, alignment=Qt.AlignmentFlag.AlignCenter)

        hdr = QLabel("JARVIS IS READY")
        hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr.setFont(QFont(UI_FONT, 20, QFont.Weight.Bold))
        lay.addWidget(hdr)

        self._ready_detail = QLabel(
            f"Your Gemini API connection is verified and encrypted with {config_manager.gemini_vault_backend()}."
        )
        self._ready_detail.setWordWrap(True)
        self._ready_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._ready_detail.setFont(QFont(UI_FONT, 10))
        self._ready_detail.setStyleSheet("color: #B0B7C4;")
        lay.addWidget(self._ready_detail)

        lay.addStretch()

        launch_btn = QPushButton("Launch JARVIS")
        launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        launch_btn.setFixedWidth(180)
        launch_btn.setStyleSheet(self._btn_pri())
        launch_btn.clicked.connect(self._finish_verified)
        lay.addWidget(launch_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        return w

    # ── Handlers ──────────────────────────────────────────────────────────────
    def _toggle_eye(self) -> None:
        masked = self._key_in.echoMode() == QLineEdit.EchoMode.Password
        self._key_in.setEchoMode(QLineEdit.EchoMode.Normal if masked else QLineEdit.EchoMode.Password)
        self._eye_btn.setText("Hide" if masked else "Show")

    def _paste_key(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            txt = (cb.text() or "").strip()
            if txt:
                self._key_in.setText(txt)

    def _verify_clicked(self) -> None:
        if self._verifying:
            return
        raw = self._key_in.text().strip()
        if not raw:
            self._set_verify_ui("Invalid API Key.", False, "API key field is empty.")
            return

        self._verifying = True
        self._verify_btn.setEnabled(False)
        self._set_verify_ui("Verifying...", None, "Checking authentication with Google Gemini API…")

        def _worker() -> None:
            status_lbl, ok, detail = config_manager.verify_gemini_api_key(raw)
            self._verify_sig.emit(status_lbl, ok, detail, raw if ok else "")

        threading.Thread(target=_worker, daemon=True, name="jarvis-gemini-verify").start()

    def _set_verify_ui(self, state_txt: str, ok: bool | None, detail: str) -> None:
        if ok is True:
            col = "#4ADE80"
            bd = "rgba(34, 197, 94, 0.45)"
        elif ok is False:
            col = "#FCA5A5"
            bd = "rgba(239, 68, 68, 0.45)"
        else:
            col = "#A5B4FC"
            bd = "#7770EA"
        self._status_box.setStyleSheet(
            f"background: #1D2028; border: 1px solid {bd}; border-radius: 9px;"
        )
        self._state_lbl.setText(state_txt)
        self._state_lbl.setStyleSheet(f"color: {col}; border: none;")
        self._detail_lbl.setText(detail)
        self._detail_lbl.setStyleSheet("color: #B0B7C4; border: none;")

    def _on_verify_result(self, status_lbl: str, ok: bool, detail: str, key: str) -> None:
        self._verifying = False
        self._verify_btn.setEnabled(True)
        self._set_verify_ui(status_lbl, ok, detail)
        if ok and key:
            self._verified_key = key
            config_manager.save_api_keys(key)
            self._key_in.clear()
            self._stack.setCurrentIndex(2)

    def _finish_verified(self) -> None:
        self._pulse.stop()
        self.completed.emit(True)
        self.accept()

    def _skip(self) -> None:
        self._pulse.stop()
        self.completed.emit(False)
        self.reject()

    def reject(self) -> None:
        self._pulse.stop()
        if not self._verified_key:
            self.completed.emit(False)
        super().reject()

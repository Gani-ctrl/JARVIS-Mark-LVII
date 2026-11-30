"""First-run setup wizard for Mark-LVII-Jarvis."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QStackedWidget, QWidget
)
from ui_kit.theme import TOKENS
from ui_kit.components import GlassCard, GlowButton, ToggleSwitch


class FirstRunWizard(QDialog):
    """Step-by-step onboarding wizard."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Jarvis — First-Run Setup")
        self.resize(640, 440)
        self.setStyleSheet(f"background-color: {TOKENS['bg_app']}; color: {TOKENS['text_primary']};")

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)

        self._stack = QStackedWidget()
        for title, body in [
            ("1. Welcome to Jarvis", "Choose Online (Gemini) or Offline (Ollama on your computer) in Settings."),
            ("2. Permissions & Safety", "Confirmation prompts are ON by default before shell or file-delete actions."),
            ("3. Ready to Go", "Try: 'Open Firefox', 'What is on my calendar?', or 'Check system status'."),
        ]:
            page = QWidget()
            pl = QVBoxLayout(page)
            card = GlassCard(title)
            card.root.addWidget(QLabel(body))
            pl.addWidget(card)
            pl.addStretch()
            self._stack.addWidget(page)
        root.addWidget(self._stack, stretch=1)

        nav = QHBoxLayout()
        skip_btn = GlowButton("Skip", "ghost")
        skip_btn.clicked.connect(self.reject)
        back_btn = GlowButton("Back", "ghost")
        next_btn = GlowButton("Next", "primary")
        back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(max(0, self._stack.currentIndex() - 1)))
        def _next():
            if self._stack.currentIndex() >= self._stack.count() - 1:
                self.accept()
            else:
                self._stack.setCurrentIndex(self._stack.currentIndex() + 1)
        next_btn.clicked.connect(_next)
        nav.addWidget(skip_btn)
        nav.addStretch()
        nav.addWidget(back_btn)
        nav.addWidget(next_btn)
        root.addLayout(nav)

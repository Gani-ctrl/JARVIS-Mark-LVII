"""Qt front end for the first-conversation onboarding.

Two dialogs, both thin wrappers over ``core.onboarding_flow`` (all rules live
there, so they are unit-tested without Qt):

* ``FirstConversationDialog`` — the warm intro + one question at a time, every
  one skippable, resumable, with a plain-language "stored on this computer" note.
* ``AboutYouDialog`` — "What I know about you": every answer editable, every
  other remembered fact visible and removable, and one big Delete-everything.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core import onboarding_flow as ob
from memory import memory_manager

UI_FONT = "Segoe UI"

_QSS = f"""
QDialog {{ background: #17191F; color: #F4F5F7; font-family: '{UI_FONT}'; }}
QLabel {{ color: #F4F5F7; background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #383E49; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QLineEdit {{ background: #1A1D24; color: #F4F5F7; border: 1px solid #383E49;
            border-radius: 8px; padding: 9px 12px; font-size: 13px; }}
QLineEdit:focus {{ border: 1px solid #7770EA; }}
QPushButton#primary {{ background: #7770EA; color: #FFFFFF; border: none; border-radius: 8px;
            padding: 9px 18px; font-size: 13px; font-weight: 600; }}
QPushButton#primary:hover {{ background: #8A84F2; }}
QPushButton#secondary {{ background: #292E38; color: #F4F5F7; border: 1px solid #383E49;
            border-radius: 8px; padding: 8px 14px; font-size: 12px; }}
QPushButton#secondary:hover {{ background: #333946; }}
QPushButton#chip {{ background: #222630; color: #B0B7C4; border: 1px solid #383E49;
            border-radius: 12px; padding: 4px 12px; font-size: 11px; }}
QPushButton#chip:hover {{ color: #FFFFFF; border-color: #7770EA; }}
QPushButton#link {{ background: transparent; color: #858E9C; border: none; font-size: 11px;
            text-decoration: underline; }}
QPushButton#link:hover {{ color: #F4F5F7; }}
QPushButton#danger {{ background: transparent; color: #F87171; border: 1px solid #7F1D1D;
            border-radius: 8px; padding: 8px 14px; font-size: 12px; font-weight: 600; }}
QPushButton#danger:hover {{ background: #7F1D1D; color: #FFFFFF; }}
"""


def _label(text: str, size: int = 10, color: str = "#F4F5F7", bold: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setFont(QFont(UI_FONT, size, QFont.Weight.Bold if bold else QFont.Weight.Normal))
    lbl.setStyleSheet(f"color: {color};")
    return lbl


def _btn(text: str, kind: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _bubble(text: str) -> QFrame:
    """JARVIS 'speech bubble'."""
    f = QFrame()
    f.setStyleSheet("QFrame { background: #222630; border: 1px solid #383E49; border-radius: 12px; }")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 12, 16, 12)
    lbl = _label(text, 11)
    lbl.setStyleSheet("color: #F4F5F7; border: none;")
    lay.addWidget(lbl)
    return f


# ═════════════════════════════════════════════════════════════════════════════
# First conversation
# ═════════════════════════════════════════════════════════════════════════════

class FirstConversationDialog(QDialog):
    """Intro, then one skippable question at a time. Closing the window at any
    point is safe: progress is saved after every step and resumes next launch."""

    def __init__(self, parent=None, person_id: str | None = None):
        super().__init__(parent)
        self.flow = ob.OnboardingFlow(person_id)
        self._step: ob.Step | None = None
        self.setWindowTitle("JARVIS — Let's get acquainted")
        self.setModal(True)
        self.setFixedSize(560, 520)
        self.setStyleSheet(_QSS)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(34, 28, 34, 20)
        self._root.setSpacing(10)

        self._progress = _label("", 9, "#858E9C")
        self._root.addWidget(self._progress)
        self._body = QVBoxLayout()
        self._body.setSpacing(10)
        self._root.addLayout(self._body, 1)

        note = _label("🔒 " + ob.storage_note(), 8, "#858E9C")
        self._root.addWidget(note)

        if self.flow.state["intro_seen"]:
            self._show_next()
        else:
            self._show_intro()

    # -- helpers ---------------------------------------------------------------

    def _clear(self) -> None:
        """Remove the current screen. Widgets are only hidden + deleteLater()'d,
        never reparented: this runs from a button's click handler, and tearing
        down the button that is still emitting its signal crashes Qt on Windows
        (the repo's MemoryOverlay documents the same hazard)."""
        def _drop(item) -> None:
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
                return
            lay = item.layout()
            if lay is not None:
                while lay.count():
                    _drop(lay.takeAt(0))
                lay.deleteLater()

        while self._body.count():
            _drop(self._body.takeAt(0))

    def _set_progress(self) -> None:
        done, total = self.flow.progress()
        self._progress.setText(f"Question {min(done + 1, total)} of {total}  ·  all optional")

    # -- screens ---------------------------------------------------------------

    def _show_intro(self) -> None:
        self._clear()
        self._progress.setText("Welcome")
        self._body.addWidget(_label("Hello, I'm JARVIS.", 20, bold=True))
        self._body.addWidget(_bubble(ob.INTRO_TEXT))
        self._body.addWidget(_label(
            "I'll ask five short questions — your name, what you do, what you'd like "
            "help with, your working hours and your language. I won't ask anything else.",
            10, "#B0B7C4"))
        self._body.addStretch()
        row = QHBoxLayout()
        later = _btn("Not now", "secondary")
        later.clicked.connect(self.reject)          # resumes next launch
        start = _btn("Let's begin", "primary")
        start.clicked.connect(self._begin)
        start.setDefault(True)
        row.addWidget(later)
        row.addStretch()
        row.addWidget(start)
        self._body.addLayout(row)

    def _begin(self) -> None:
        self.flow.mark_intro_seen()
        QTimer.singleShot(0, self._show_next)

    def _show_next(self) -> None:
        step = self.flow.next_step()
        if step is None:
            self._show_done()
            return
        self._step = step
        self._clear()
        self._set_progress()
        self._body.addWidget(_bubble(step.question))
        self._body.addWidget(_label(step.why, 9, "#858E9C"))

        self._input = QLineEdit()
        self._input.setPlaceholderText(step.placeholder)
        self._input.setMaxLength(ob.MAX_ANSWER_LEN)
        self._input.returnPressed.connect(self._submit)
        self._body.addWidget(self._input)

        if step.suggestions:
            chips = QHBoxLayout()
            chips.setSpacing(6)
            for s in step.suggestions:
                c = _btn(s, "chip")
                c.clicked.connect(lambda _=False, t=s: self._input.setText(t))
                chips.addWidget(c)
            chips.addStretch()
            self._body.addLayout(chips)

        self._body.addStretch()
        row = QHBoxLayout()
        skip_rest = _btn("Skip the rest", "link")
        skip_rest.clicked.connect(self._skip_rest)
        skip = _btn("Skip", "secondary")
        skip.clicked.connect(self._skip)
        nxt = _btn("Next", "primary")
        nxt.clicked.connect(self._submit)
        nxt.setDefault(True)
        row.addWidget(skip_rest)
        row.addStretch()
        row.addWidget(skip)
        row.addWidget(nxt)
        self._body.addLayout(row)
        self._input.setFocus()

    def _show_done(self) -> None:
        self._clear()
        self._progress.setText("All set")
        rows = [r for r in self.flow.profile() if r["value"]]
        name = next((r["value"] for r in rows if r["id"] == "name"), "")
        self._body.addWidget(_label(f"Thank you{', ' + name if name else ''}.", 20, bold=True))
        if rows:
            self._body.addWidget(_bubble("Here is what I noted:\n" + "\n".join(
                f"•  {r['label']}: {r['value']}" for r in rows)))
        else:
            self._body.addWidget(_bubble("You skipped everything — that's fine. I haven't stored anything."))
        self._body.addWidget(_label(
            "You can change or delete any of this anytime: Settings → “What I know about you”.",
            10, "#B0B7C4"))
        self._body.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        done = _btn("Done", "primary")
        done.clicked.connect(self.accept)
        row.addWidget(done)
        self._body.addLayout(row)

    # -- actions ---------------------------------------------------------------

    def _submit(self) -> None:
        if self._step is None:
            return
        self.flow.answer(self._step.id, self._input.text())  # empty == skip
        QTimer.singleShot(0, self._show_next)

    def _skip(self) -> None:
        if self._step is not None:
            self.flow.skip(self._step.id)
        QTimer.singleShot(0, self._show_next)

    def _skip_rest(self) -> None:
        self.flow.skip_all()
        QTimer.singleShot(0, self._show_done)


# ═════════════════════════════════════════════════════════════════════════════
# "What I know about you"
# ═════════════════════════════════════════════════════════════════════════════

class AboutYouDialog(QDialog):
    """Everything JARVIS knows, editable, with one button to delete it all."""

    changed = pyqtSignal()

    def __init__(self, parent=None, person_id: str | None = None):
        super().__init__(parent)
        self.flow = ob.OnboardingFlow(person_id)
        self.person_id = person_id
        self.setWindowTitle("What I know about you")
        self.setModal(True)
        self.setMinimumSize(580, 560)
        self.setStyleSheet(_QSS)
        self._edits: dict[str, QLineEdit] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 18)
        outer.setSpacing(8)
        outer.addWidget(_label("What I know about you", 18, bold=True))
        outer.addWidget(_label("🔒 " + ob.storage_note(), 9, "#858E9C"))

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self._scroll, 1)

        self._status = _label("", 9, "#4ADE80")
        outer.addWidget(self._status)

        row = QHBoxLayout()
        self._delete_btn = _btn("Delete everything I know", "danger")
        self._delete_btn.clicked.connect(self._delete_all)
        close = _btn("Close", "secondary")
        close.clicked.connect(self.accept)
        row.addWidget(self._delete_btn)
        row.addStretch()
        row.addWidget(close)
        outer.addLayout(row)
        self._rebuild()

    def _rebuild(self) -> None:
        self._edits.clear()
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 4, 8, 4)
        lay.setSpacing(8)

        lay.addWidget(_label("From our first conversation — edit any of it:", 10, "#B0B7C4"))
        for r in self.flow.profile():
            lay.addWidget(_label(r["label"], 9, "#858E9C"))
            line = QHBoxLayout()
            edit = QLineEdit(r["value"])
            edit.setMaxLength(ob.MAX_ANSWER_LEN)
            edit.setPlaceholderText("(not set)" if r["status"] != "skipped" else "(skipped)")
            self._edits[r["id"]] = edit
            save = _btn("Save", "secondary")
            save.clicked.connect(lambda _=False, i=r["id"]: self._save(i))
            edit.returnPressed.connect(lambda i=r["id"]: self._save(i))
            line.addWidget(edit, 1)
            line.addWidget(save)
            lay.addLayout(line)

        onboarding_keys = {s.key for s in ob.STEPS}
        others = [e for e in memory_manager.all_entries_for_ui(self.person_id)
                  if not (e["category"] == ob.CATEGORY and e["key"] in onboarding_keys)]
        lay.addSpacing(10)
        lay.addWidget(_label(
            f"Other things I've picked up in conversation ({len(others)}):", 10, "#B0B7C4"))
        if not others:
            lay.addWidget(_label("Nothing else yet.", 9, "#858E9C"))
        for e in others:
            line = QHBoxLayout()
            txt = _label(f"<b>{e['key'].replace('_', ' ')}</b> — {e['value']}", 9)
            rm = _btn("✕", "chip")
            rm.setToolTip("Forget this")
            rm.setFixedWidth(30)
            rm.clicked.connect(lambda _=False, c=e["category"], k=e["key"]: self._forget(c, k))
            line.addWidget(txt, 1)
            line.addWidget(rm)
            lay.addLayout(line)
        lay.addStretch()
        self._scroll.setWidget(inner)

    def _save(self, step_id: str) -> None:
        self.flow.edit(step_id, self._edits[step_id].text())
        self._status.setText("✓ Saved on this computer.")
        self.changed.emit()
        QTimer.singleShot(0, self._rebuild)

    def _forget(self, category: str, key: str) -> None:
        memory_manager.forget(key, category, person_id=self.person_id)
        self._status.setText("✓ Forgotten.")
        self.changed.emit()
        QTimer.singleShot(0, self._rebuild)

    def _delete_all(self) -> None:
        ans = QMessageBox.question(
            self, "Delete everything?",
            "This permanently deletes everything I've stored about you on this computer "
            "(your answers and anything I learned in conversation). I will ask my "
            "getting-to-know-you questions again next time.\n\nDelete it all?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.flow.delete_everything()
        self._status.setText("✓ Everything deleted.")
        self.changed.emit()
        QTimer.singleShot(0, self._rebuild)

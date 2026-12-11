"""First-conversation onboarding: what JARVIS asks the owner, and how it remembers.

This module is the *logic* only — no Qt, no network — so it can be unit-tested
and reused by any front end (the HUD dialog today, voice tomorrow).

Rules it enforces (from the module brief):

* **Ask only what is useful.** Five questions: name, what they do, what they
  want help with, working hours, language. No age, gender, address, etc.
* **Every question is skippable.** ``skip()`` or an empty answer both skip.
* **Never ask twice.** A step is "done" once it is answered *or* skipped, and
  a step whose fact is already in memory (e.g. the name was learned from face
  recognition) is treated as answered without asking.
* **Resume if interrupted.** Progress is written to disk after every single
  step (atomically), so killing the app mid-flow loses nothing.
* **Everything local, everything editable, one-click delete.** Answers go into
  the existing per-person memory store (``memory.memory_manager``), which is
  already what feeds the assistant's prompt — so they are actually used in
  conversation. ``edit()`` changes an answer later, ``delete_everything()``
  wipes memory + progress + the saved name.

Where things live (all on this computer, nothing is uploaded):

* answers      -> the person's memory file (``memory/long_term.json`` or
                  ``memory/users/<id>.json``)
* progress     -> ``<same file>.onboarding.json`` next to it, so deleting a
                  person's memory deletes their progress too
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from memory import memory_manager

# ── The questions ────────────────────────────────────────────────────────────

MAX_ANSWER_LEN = 200
SKIP_WORDS = {"skip", "pass", "later", "no thanks", "no thank you", "prefer not to say"}

STATE_VERSION = 1

INTRO_TEXT = (
    "Hello, I'm JARVIS — your personal assistant. "
    "To be genuinely useful I'd like to learn a few small things about you. "
    "Every question is optional, you can change any answer later, and "
    "everything stays on this computer."
)


@dataclass(frozen=True)
class Step:
    id: str            # stable id used in the progress file
    key: str           # memory key (always category "identity")
    label: str         # short name shown in the "what I know about you" screen
    question: str      # what JARVIS says
    why: str           # one line: why we ask (shown under the question)
    placeholder: str
    suggestions: tuple[str, ...] = ()


STEPS: tuple[Step, ...] = (
    Step("name", "name", "Name",
         "What should I call you?",
         "So I can address you properly.",
         "Your first name or a nickname"),
    Step("role", "job", "What you do",
         "What do you do — work, study, or something else?",
         "So my suggestions fit your day.",
         "e.g. software engineer, student, shop owner"),
    Step("help", "help_wanted", "Wants help with",
         "What would you most like help with?",
         "So I start with what matters to you.",
         "e.g. emails, scheduling, coding, reminders",
         ("Emails", "Scheduling", "Coding", "Reminders", "Research")),
    Step("hours", "working_hours", "Working hours",
         "What are your usual working hours?",
         "So I don't suggest reminders at odd times.",
         "e.g. 9am–6pm, Mon–Fri",
         ("9am–6pm", "10am–7pm", "Evenings only", "Flexible")),
    Step("language", "preferred_language", "Preferred language",
         "Which language do you prefer I reply in?",
         "So I answer the way you're most comfortable.",
         "e.g. English, हिन्दी, Hinglish",
         ("English", "हिन्दी", "Hinglish")),
)
_BY_ID = {s.id: s for s in STEPS}

CATEGORY = "identity"


def storage_note() -> str:
    """Plain-language privacy note shown at the start and in the profile screen."""
    return (
        "Everything you tell me is stored only on this computer, in a file "
        f"at {memory_manager._resolve_memory_path()}. "
        "Nothing is uploaded except what you say in a conversation. "
        "You can see, edit or delete it anytime from “What I know about you”."
    )


def clean_answer(text: str | None) -> str:
    """Trim, collapse whitespace, strip control characters, cap the length."""
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    return t[:MAX_ANSWER_LEN].rstrip()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ── The flow ─────────────────────────────────────────────────────────────────

class OnboardingFlow:
    """One person's onboarding progress. Cheap to construct; reads/writes disk
    on every mutation so a crash never loses an answer."""

    def __init__(self, person_id: str | None = None):
        self.person_id = person_id
        self.state = self._load_state()

    # -- persistence ---------------------------------------------------------

    @property
    def state_path(self) -> Path:
        # Resolved on every call (not cached) so it always follows the active
        # person and any test that points the memory store at a temp folder.
        mem = memory_manager._resolve_memory_path(self.person_id)
        return mem.with_name(mem.stem + ".onboarding.json")

    @staticmethod
    def _fresh_state() -> dict:
        return {"version": STATE_VERSION, "intro_seen": False,
                "answered": {}, "skipped": {}, "finished": False}

    def _load_state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") == STATE_VERSION:
                base = self._fresh_state()
                base.update({k: data[k] for k in base if k in data})
                if not isinstance(base["answered"], dict):
                    base["answered"] = {}
                if not isinstance(base["skipped"], dict):
                    base["skipped"] = {}
                return base
        except (OSError, ValueError):
            pass  # missing or corrupt file == start fresh, never crash startup
        return self._fresh_state()

    def _save_state(self) -> None:
        path = self.state_path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(tmp, path)  # atomic: a crash can't leave a half-written file

    # -- reading progress ----------------------------------------------------

    def _memory_value(self, step: Step) -> str:
        entry = (memory_manager.load_memory(self.person_id)
                 .get(CATEGORY, {}).get(step.key))
        return memory_manager._entry_value(entry)

    def is_done(self, step: Step) -> bool:
        """Answered, skipped, or already known from memory — never ask again."""
        return (step.id in self.state["answered"]
                or step.id in self.state["skipped"]
                or bool(self._memory_value(step)))

    def next_step(self) -> Step | None:
        for step in STEPS:
            if not self.is_done(step):
                return step
        if not self.state["finished"]:
            self.state["finished"] = True
            self._save_state()
        return None

    def is_complete(self) -> bool:
        return self.next_step() is None

    def progress(self) -> tuple[int, int]:
        done = sum(1 for s in STEPS if self.is_done(s))
        return done, len(STEPS)

    def mark_intro_seen(self) -> None:
        if not self.state["intro_seen"]:
            self.state["intro_seen"] = True
            self._save_state()

    # -- answering -----------------------------------------------------------

    def answer(self, step_id: str, text: str) -> bool:
        """Record an answer. Empty text or a skip word counts as a skip.
        Returns True if a value was stored, False if it was a skip."""
        step = _BY_ID[step_id]
        value = clean_answer(text)
        if not value or value.lower() in SKIP_WORDS:
            self.skip(step_id)
            return False
        self._write_value(step, value)
        self.state["skipped"].pop(step.id, None)
        self.state["answered"][step.id] = _now()
        self._save_state()
        return True

    def skip(self, step_id: str) -> None:
        step = _BY_ID[step_id]
        if step.id not in self.state["answered"]:
            self.state["skipped"][step.id] = _now()
            self._save_state()

    def skip_all(self) -> None:
        """'Skip the rest' — every remaining question is marked skipped."""
        for step in STEPS:
            if not self.is_done(step):
                self.state["skipped"][step.id] = _now()
        self.state["finished"] = True
        self._save_state()

    # -- editing later (settings screen) --------------------------------------

    def edit(self, step_id: str, text: str) -> None:
        """Change an answer after onboarding. Clearing it forgets the fact."""
        step = _BY_ID[step_id]
        value = clean_answer(text)
        if not value:
            memory_manager.forget(step.key, CATEGORY, person_id=self.person_id)
            self._sync_user_name(step, "")
            self.state["answered"].pop(step.id, None)
            self.state["skipped"][step.id] = _now()
        else:
            self._write_value(step, value)
            self.state["skipped"].pop(step.id, None)
            self.state["answered"][step.id] = _now()
        self._save_state()

    def _write_value(self, step: Step, value: str) -> None:
        memory_manager.update_memory(
            {CATEGORY: {step.key: {"value": value}}}, person_id=self.person_id)
        self._sync_user_name(step, value)

    def _sync_user_name(self, step: Step, value: str) -> None:
        """main.py addresses the user by config 'user_name'; keep it in step
        with the name they gave us (only for the default, non-face-recognised
        profile — a recognised person's name lives in their own memory)."""
        if step.id != "name":
            return
        if self.person_id or memory_manager.get_active_person()[0]:
            return
        try:
            from memory import config_manager
            config_manager._patch_config(user_name=value)
        except Exception as e:  # noqa: BLE001 - config problems must never break onboarding
            print(f"[Onboarding] could not sync user_name: {e}")

    # -- the "what I know about you" screen ------------------------------------

    def profile(self) -> list[dict]:
        """One row per onboarding question: current value (or '') + status."""
        rows = []
        for step in STEPS:
            value = self._memory_value(step)
            rows.append({
                "id": step.id, "label": step.label, "value": value,
                "status": "answered" if value else
                          ("skipped" if step.id in self.state["skipped"] else "not asked"),
                "placeholder": step.placeholder,
            })
        return rows

    def delete_everything(self) -> None:
        """One click: wipe this person's memory, onboarding progress and the
        saved display name. After this the flow starts from scratch."""
        memory_manager.delete_all_memory(person_id=self.person_id)
        try:
            self.state_path.unlink()
        except FileNotFoundError:
            pass
        if not (self.person_id or memory_manager.get_active_person()[0]):
            try:
                from memory import config_manager
                config_manager._patch_config(user_name="")
            except Exception as e:  # noqa: BLE001 - best effort
                print(f"[Onboarding] could not clear user_name: {e}")
        self.state = self._fresh_state()

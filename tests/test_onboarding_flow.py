"""Tests for the first-run onboarding conversation (core/onboarding_flow.py)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import onboarding_flow as ob
from memory import config_manager, memory_manager


class OnboardingTestCase(unittest.TestCase):
    """Point the memory store + config at a throw-away folder for each test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(memory_manager, "MEMORY_PATH", tmp / "long_term.json"),
            mock.patch.object(memory_manager, "USER_PROFILES_DIR", tmp / "users"),
            mock.patch.object(config_manager, "CONFIG_DIR", tmp / "config"),
            mock.patch.object(config_manager, "CONFIG_FILE", tmp / "config" / "api_keys.json"),
        ]
        for p in self._patches:
            p.start()
        memory_manager.set_active_person(None)
        self.tmp = tmp

    def tearDown(self):
        for p in self._patches:
            p.stop()
        memory_manager.set_active_person(None)
        self._tmp.cleanup()


class TestQuestions(OnboardingTestCase):
    def test_asks_only_the_five_useful_things(self):
        self.assertEqual([s.id for s in ob.STEPS],
                         ["name", "role", "help", "hours", "language"])
        text = " ".join(s.question.lower() for s in ob.STEPS)
        for forbidden in ("age", "gender", "address", "birthday", "phone", "salary"):
            self.assertNotIn(forbidden, text.split(), forbidden)

    def test_flow_asks_in_order(self):
        f = ob.OnboardingFlow()
        seen = []
        while (s := f.next_step()):
            seen.append(s.id)
            f.answer(s.id, "x")
        self.assertEqual(seen, ["name", "role", "help", "hours", "language"])
        self.assertTrue(f.is_complete())


class TestSkipAndNoRepeat(OnboardingTestCase):
    def test_skip_does_not_store_and_is_not_asked_again(self):
        f = ob.OnboardingFlow()
        f.skip("name")
        self.assertNotEqual(f.next_step().id, "name")
        self.assertEqual(memory_manager.load_memory()["identity"], {})

    def test_empty_and_skip_words_count_as_skip(self):
        f = ob.OnboardingFlow()
        self.assertFalse(f.answer("name", "   "))
        self.assertFalse(f.answer("role", "Skip"))
        self.assertIn("name", f.state["skipped"])
        self.assertIn("role", f.state["skipped"])
        self.assertEqual(memory_manager.load_memory()["identity"], {})

    def test_never_asks_what_memory_already_knows(self):
        memory_manager.update_memory({"identity": {"name": {"value": "Sandhya"}}})
        f = ob.OnboardingFlow()
        self.assertEqual(f.next_step().id, "role")

    def test_skip_all_completes(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        f.skip_all()
        self.assertTrue(f.is_complete())
        self.assertIsNone(f.next_step())
        self.assertEqual(memory_manager.load_memory()["identity"]["name"]["value"], "Sandhya")


class TestResume(OnboardingTestCase):
    def test_progress_survives_a_restart(self):
        f1 = ob.OnboardingFlow()
        f1.mark_intro_seen()
        f1.answer("name", "Sandhya")
        f1.skip("role")
        del f1  # "app killed"

        f2 = ob.OnboardingFlow()
        self.assertTrue(f2.state["intro_seen"])
        self.assertEqual(f2.next_step().id, "help")      # resumes where it stopped
        self.assertEqual(f2.progress(), (2, 5))

    def test_corrupt_progress_file_starts_fresh_without_crashing(self):
        f = ob.OnboardingFlow()
        f.state_path.parent.mkdir(parents=True, exist_ok=True)
        f.state_path.write_text("{not json", encoding="utf-8")
        self.assertEqual(ob.OnboardingFlow().next_step().id, "name")

    def test_progress_is_saved_atomically(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        self.assertTrue(f.state_path.exists())
        self.assertFalse(f.state_path.with_suffix(".tmp").exists())
        json.loads(f.state_path.read_text(encoding="utf-8"))


class TestEditAndDelete(OnboardingTestCase):
    def test_edit_changes_value_and_clearing_forgets_it(self):
        f = ob.OnboardingFlow()
        f.answer("hours", "9am–6pm")
        f.edit("hours", "10am–7pm")
        self.assertEqual(memory_manager.load_memory()["identity"]["working_hours"]["value"], "10am–7pm")
        f.edit("hours", "")
        self.assertNotIn("working_hours", memory_manager.load_memory()["identity"])

    def test_name_is_synced_to_config_for_main_prompt(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        self.assertEqual(config_manager.get_user_name(), "Sandhya")
        f.edit("name", "Sandy")
        self.assertEqual(config_manager.get_user_name(), "Sandy")

    def test_delete_everything_wipes_memory_progress_and_name(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        f.answer("role", "Engineer")
        memory_manager.remember("pet", "dog", "notes")        # something learned later
        f.delete_everything()
        self.assertEqual(memory_manager.all_entries_for_ui(), [])
        self.assertFalse(f.state_path.exists())
        self.assertEqual(config_manager.get_user_name(), "")
        self.assertEqual(ob.OnboardingFlow().next_step().id, "name")   # starts over

    def test_answers_are_cleaned_and_capped(self):
        f = ob.OnboardingFlow()
        f.answer("name", "  Sand\x00hya \n  S  ")
        self.assertEqual(memory_manager.load_memory()["identity"]["name"]["value"], "Sand hya S")
        f.answer("role", "x" * 1000)
        self.assertLessEqual(len(memory_manager.load_memory()["identity"]["job"]["value"]), ob.MAX_ANSWER_LEN)


class TestUsedInConversation(OnboardingTestCase):
    def test_answers_reach_the_system_prompt(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        f.answer("role", "Software engineer")
        f.answer("help", "emails and scheduling")
        f.answer("hours", "9am–6pm")
        f.answer("language", "Hinglish")
        prompt = memory_manager.format_memory_for_prompt()
        for expected in ("Sandhya", "Software engineer", "emails and scheduling",
                         "9am–6pm", "Hinglish"):
            self.assertIn(expected, prompt)
        self.assertIn("Prefers replies in", prompt)
        self.assertIn("working hours", prompt)

    def test_recall_tool_can_find_onboarding_answers(self):
        ob.OnboardingFlow().answer("hours", "9am–6pm")
        self.assertIn("9am–6pm", memory_manager.search_memory("working hours"))

    def test_per_person_isolation_with_face_recognition(self):
        ob.OnboardingFlow(person_id="alice").answer("name", "Alice")
        ob.OnboardingFlow(person_id="bob").answer("name", "Bob")
        self.assertEqual(ob.OnboardingFlow(person_id="alice").profile()[0]["value"], "Alice")
        self.assertEqual(ob.OnboardingFlow(person_id="bob").profile()[0]["value"], "Bob")
        # a recognised person's name must not overwrite the owner's saved display name
        self.assertEqual(config_manager.get_user_name(), "")


class TestProfileAndNote(OnboardingTestCase):
    def test_profile_shows_status_per_question(self):
        f = ob.OnboardingFlow()
        f.answer("name", "Sandhya")
        f.skip("role")
        rows = {r["id"]: r for r in f.profile()}
        self.assertEqual(rows["name"]["status"], "answered")
        self.assertEqual(rows["role"]["status"], "skipped")
        self.assertEqual(rows["help"]["status"], "not asked")

    def test_storage_note_says_local(self):
        note = ob.storage_note().lower()
        self.assertIn("only on this computer", note)
        self.assertIn("long_term.json", note)


if __name__ == "__main__":
    unittest.main()

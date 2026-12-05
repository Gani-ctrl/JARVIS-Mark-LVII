"""
tests/test_identity_system.py — Unit and integration tests for
persistent identity memory, face embedding matching, speaker identification,
and multimodal corroboration.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from core.identity_engine import FaceMatch, IdentityManager, SpeakerMatch
from core.identity_store import IdentityStore


class TestIdentityStorePersistence(unittest.TestCase):
    def test_register_persist_across_restart_and_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "identities.db"
            key = Path(tmp) / ".identity_key"

            store1 = IdentityStore(db_path=db, key_path=key)
            pid = store1.register_person("Mohit Raj", preferred_name="Mohit", relationship="Owner", consent_status="granted")
            emb = np.ones(128, dtype=np.float32)
            emb /= np.linalg.norm(emb)
            store1.add_face_profile(pid, emb)
            store1.add_voice_profile(pid, np.ones(32, dtype=np.float32) / np.sqrt(32))

            # Simulate app restart with a new IdentityStore instance
            store2 = IdentityStore(db_path=db, key_path=key)
            people = store2.list_people()
            self.assertEqual(len(people), 1)
            self.assertEqual(people[0]["preferred_name"], "Mohit")
            self.assertEqual(len(store2.get_all_face_profiles()), 1)
            self.assertEqual(len(store2.get_all_voice_profiles()), 1)

            # Delete person -> cascading removal of biometric profiles
            self.assertTrue(store2.delete_person(pid))
            self.assertEqual(len(store2.list_people()), 0)
            self.assertEqual(len(store2.get_all_face_profiles()), 0)
            self.assertEqual(len(store2.get_all_voice_profiles()), 0)

    def test_consent_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IdentityStore(db_path=Path(tmp) / "id.db", key_path=Path(tmp) / "k")
            with self.assertRaises(PermissionError):
                store.register_person("Rahul", consent_status="denied")


class TestSpeakerAndMultimodal(unittest.TestCase):
    def test_two_speakers_differentiation_and_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IdentityStore(db_path=Path(tmp) / "id.db", key_path=Path(tmp) / "k")
            mgr = IdentityManager(store=store)

            sr = 16000
            t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
            audio_mohit = 0.2 * np.sin(2 * np.pi * 220 * t)
            audio_rahul = 0.2 * np.sin(2 * np.pi * 660 * t)
            audio_unknown = 0.2 * np.sin(2 * np.pi * 1500 * t)

            pid_m = store.register_person("Mohit Raj", "Mohit", consent_status="granted")
            pid_r = store.register_person("Rahul Kumar", "Rahul", consent_status="granted")
            store.add_voice_profile(pid_m, mgr.speaker.compute_voice_embedding(audio_mohit, sr))
            store.add_voice_profile(pid_r, mgr.speaker.compute_voice_embedding(audio_rahul, sr))

            m1 = mgr.speaker.identify_speaker(audio_mohit, sr, store)
            self.assertTrue(m1.recognized)
            self.assertEqual(m1.name, "Mohit")

            m2 = mgr.speaker.identify_speaker(audio_rahul, sr, store)
            self.assertTrue(m2.recognized)
            self.assertEqual(m2.name, "Rahul")

            m_unk = mgr.speaker.identify_speaker(audio_unknown, sr, store)
            self.assertFalse(m_unk.recognized)
            self.assertIn("not entirely sure", m_unk.message.lower())

    def test_multimodal_corroboration_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IdentityStore(db_path=Path(tmp) / "id.db", key_path=Path(tmp) / "k")
            mgr = IdentityManager(store=store)

            face_m = FaceMatch((0, 0, 100, 100), "p1", "Mohit", 0.91, 50.0, True)
            spk_m = SpeakerMatch("p1", "Mohit", 0.93, 0.1, True)
            res = mgr.corroborate([face_m], spk_m)
            self.assertEqual(res["status"], "corroborated")
            self.assertEqual(res["name"], "Mohit")

            # Camera sees Mohit, but Rahul is speaking -> do not misattribute
            spk_r = SpeakerMatch("p2", "Rahul", 0.89, 0.1, True)
            res_diff = mgr.corroborate([face_m], spk_r)
            self.assertEqual(res_diff["status"], "speaker_only_or_off_camera")
            self.assertEqual(res_diff["speaker_name"], "Rahul")


if __name__ == "__main__":
    unittest.main()

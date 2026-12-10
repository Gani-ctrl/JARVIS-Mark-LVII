"""
tests/test_identity_system.py — Unit and integration tests for
persistent multi-user RAG memory, face embedding matching, speaker identification,
and multimodal corroboration.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from actions.rag import RagIndex
from core.identity_engine import FaceMatch, IdentityManager, SpeakerMatch
from core.identity_store import IdentityStore
from memory import memory_manager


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
            store1.add_voice_profile(pid, np.ones(34, dtype=np.float32) / np.sqrt(34))

            store2 = IdentityStore(db_path=db, key_path=key)
            people = store2.list_people()
            self.assertEqual(len(people), 1)
            self.assertEqual(people[0]["preferred_name"], "Mohit")
            self.assertEqual(len(store2.get_all_face_profiles()), 1)
            self.assertEqual(len(store2.get_all_voice_profiles()), 1)

            self.assertTrue(store2.delete_person(pid))
            self.assertEqual(len(store2.list_people()), 0)
            self.assertEqual(len(store2.get_all_face_profiles()), 0)
            self.assertEqual(len(store2.get_all_voice_profiles()), 0)

    def test_consent_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IdentityStore(db_path=Path(tmp) / "id.db", key_path=Path(tmp) / "k")
            with self.assertRaises(PermissionError):
                store.register_person("Rahul", consent_status="denied")


class TestSpeakerFaceAndRAGMemory(unittest.TestCase):
    def test_two_speakers_differentiation_and_memory_isolation_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig_dir = memory_manager.USER_PROFILES_DIR
            memory_manager.USER_PROFILES_DIR = Path(tmp) / "users"
            try:
                db = Path(tmp) / "id.db"
                key = Path(tmp) / "k"
                store = IdentityStore(db_path=db, key_path=key)
                mgr = IdentityManager(store=store)

                sr = 16000
                t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
                audio_mohit = 0.2 * np.sin(2 * np.pi * 220 * t)
                audio_rahul = 0.2 * np.sin(2 * np.pi * 660 * t)
                audio_unknown = 0.2 * np.sin(2 * np.pi * 1500 * t)

                pid_m = store.register_person("Mohit Raj", "Mohit", consent_status="granted")
                pid_r = store.register_person("Rahul Kumar", "Rahul", consent_status="granted")
                mgr.speaker.enroll_from_audio(audio_mohit, sr, pid_m, store)
                mgr.speaker.enroll_from_audio(audio_rahul, sr, pid_r, store)

                memory_manager.remember("project", "JARVIS Mark LVII Desktop HUD", "projects", person_id=pid_m)
                memory_manager.remember("project", "Autonomous Drone Navigation", "projects", person_id=pid_r)

                store_restarted = IdentityStore(db_path=db, key_path=key)
                mgr_restarted = IdentityManager(store=store_restarted)

                verdict_m = mgr_restarted.identify_and_bind(audio_segment=audio_mohit, sample_rate=sr)
                self.assertEqual(verdict_m["active_person_id"], pid_m)
                res_m = memory_manager.search_memory("Desktop HUD")
                self.assertIn("JARVIS Mark LVII", res_m)
                self.assertNotIn("Autonomous Drone", res_m)

                verdict_r = mgr_restarted.identify_and_bind(audio_segment=audio_rahul, sample_rate=sr)
                self.assertEqual(verdict_r["active_person_id"], pid_r)
                res_r = memory_manager.search_memory("Drone")
                self.assertIn("Autonomous Drone", res_r)
                self.assertNotIn("JARVIS Mark LVII", res_r)

                m_unk = mgr_restarted.speaker.identify_speaker(audio_unknown, sr, store_restarted)
                self.assertFalse(m_unk.recognized)
                self.assertIn("not entirely sure", m_unk.message.lower())
            finally:
                memory_manager.set_active_person(None, "")
                memory_manager.USER_PROFILES_DIR = orig_dir

    def test_rag_index_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs_dir = Path(tmp) / "docs"
            docs_dir.mkdir()
            (docs_dir / "architecture.md").write_text("JARVIS uses encrypted SQLite and TF-IDF RAG.", encoding="utf-8")
            idx_file = Path(tmp) / "rag_index.json"

            rag1 = RagIndex(index_path=idx_file)
            rag1.add_folder(str(docs_dir))
            self.assertEqual(len(rag1.search("encrypted SQLite")), 1)

            rag2 = RagIndex(index_path=idx_file)
            hits = rag2.search("TF-IDF RAG")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["name"], "architecture.md")

    def test_multimodal_corroboration_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IdentityStore(db_path=Path(tmp) / "id.db", key_path=Path(tmp) / "k")
            mgr = IdentityManager(store=store)

            face_m = FaceMatch((0, 0, 100, 100), "p1", "Mohit", 0.91, 50.0, True)
            spk_m = SpeakerMatch("p1", "Mohit", 0.93, 0.1, True)
            res = mgr.corroborate([face_m], spk_m)
            self.assertEqual(res["status"], "corroborated")
            self.assertEqual(res["name"], "Mohit")

            spk_r = SpeakerMatch("p2", "Rahul", 0.89, 0.1, True)
            res_diff = mgr.corroborate([face_m], spk_r)
            self.assertEqual(res_diff["status"], "speaker_only_or_off_camera")
            self.assertEqual(res_diff["speaker_name"], "Rahul")


if __name__ == "__main__":
    unittest.main()

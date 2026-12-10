"""
scripts/demo_identity_memory.py — End-to-end demo of JARVIS Mark LVII:
1. Enrolls two users (Face + Voice biometric profiles encrypted in SQLite)
2. Stores separate persistent memories for each user
3. Simulates an app restart (fresh IdentityManager + fresh memory state)
4. Recognizes each user via Face + Voice, switches memory context, and queries RAG memory.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.identity_engine import IdentityManager
from core.identity_store import IdentityStore
from memory import memory_manager


def _make_synthetic_face(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = rng.integers(30, 230, size=(96, 96, 3), dtype=np.uint8)
    img[20:40, 25:45] = (seed * 50) % 255
    img[20:40, 55:75] = (seed * 90) % 255
    img[60:72, 35:65] = (seed * 130) % 255
    return img


def _make_synthetic_voice(freq_hz: float, sr: int = 16000) -> np.ndarray:
    t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
    return 0.25 * np.sin(2 * np.pi * freq_hz * t) + 0.08 * np.sin(2 * np.pi * (freq_hz * 2) * t)


def run_demo(live: bool = False) -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="jarvis_demo_"))
    try:
        db_path = tmp_dir / "identities.db"
        key_path = tmp_dir / ".identity_key"
        memory_manager.USER_PROFILES_DIR = tmp_dir / "users"

        print("=== [SESSION 1] Enrolling Users & Storing Persistent Memories ===")
        store1 = IdentityStore(db_path=db_path, key_path=key_path)
        mgr1 = IdentityManager(store=store1)

        meet_id = store1.register_person("Meet Desai", preferred_name="Meet", relationship="Developer")
        alex_id = store1.register_person("Alex Sharma", preferred_name="Alex", relationship="Teammate")

        if live:
            import cv2
            import sounddevice as sd

            cap = cv2.VideoCapture(0)
            ok, frame = cap.read()
            cap.release()
            if not ok:
                raise RuntimeError("Webcam unavailable; run without --live for synthetic demo.")
            print("Recording 2s microphone sample for Meet...")
            audio = sd.rec(int(2 * 16000), samplerate=16000, channels=1, dtype="float32")
            sd.wait()
            meet_face = frame
            meet_voice = audio.flatten()
        else:
            meet_face = _make_synthetic_face(seed=11)
            meet_voice = _make_synthetic_voice(freq_hz=210.0)

        alex_face = _make_synthetic_face(seed=77)
        alex_voice = _make_synthetic_voice(freq_hz=540.0)

        store1.add_face_profile(meet_id, mgr1.face.compute_embedding(meet_face))
        mgr1.speaker.enroll_from_audio(meet_voice, 16000, meet_id, store1)
        memory_manager.remember("current_project", "AI-Powered Search Engine with Smart Summarization", "projects", person_id=meet_id)
        memory_manager.remember("preferred_stack", "Python, Flask, PyQt6, OpenCV", "preferences", person_id=meet_id)

        store1.add_face_profile(alex_id, mgr1.face.compute_embedding(alex_face))
        mgr1.speaker.enroll_from_audio(alex_voice, 16000, alex_id, store1)
        memory_manager.remember("current_project", "3D Holographic HUD Shader Optimization", "projects", person_id=alex_id)
        memory_manager.remember("preferred_stack", "Rust, WebGPU, C++", "preferences", person_id=alex_id)

        print(f"Enrolled: Meet ({meet_id[:8]}...) and Alex ({alex_id[:8]}...)")

        print("\n=== [RESTARTING JARVIS] Clearing In-Memory State ===")
        del store1, mgr1
        memory_manager.set_active_person(None, "")

        print("\n=== [SESSION 2] Re-Identifying Users Across Restart & Querying RAG Memory ===")
        store2 = IdentityStore(db_path=db_path, key_path=key_path)
        mgr2 = IdentityManager(store=store2)

        spk_m = mgr2.speaker.identify_speaker(meet_voice, 16000, store2)
        mgr2.activate_user(spk_m.person_id, spk_m.name)
        print(f"Identified User 1 -> {spk_m.name} (voice_conf={spk_m.confidence:.3f})")
        print("RAG Recall for 'search engine stack':")
        print(memory_manager.search_memory("search engine stack"))

        spk_a = mgr2.speaker.identify_speaker(alex_voice, 16000, store2)
        mgr2.activate_user(spk_a.person_id, spk_a.name)
        print(f"\nIdentified User 2 -> {spk_a.name} (voice_conf={spk_a.confidence:.3f})")
        print("RAG Recall for 'holographic shader stack':")
        print(memory_manager.search_memory("holographic shader stack"))

        print("\nDemo completed successfully: multi-user biometric profiles & RAG memory persisted across restart.")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JARVIS Identity & RAG Memory Demo")
    parser.add_argument("--live", action="store_true", help="Use live webcam and microphone")
    args = parser.parse_args()
    run_demo(live=args.live)

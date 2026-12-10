"""
core/identity_engine.py — Face recognition, speaker identification & multimodal identity manager.

Cross-platform CPU-first implementation using OpenCV + NumPy, integrated directly
with IdentityStore (Fernet-encrypted SQLite) and memory_manager (per-user RAG memory).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from core.identity_store import IdentityStore
from memory import memory_manager


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


@dataclass
class FaceMatch:
    bbox: tuple[int, int, int, int]
    person_id: str | None
    name: str
    confidence: float
    quality_score: float
    recognized: bool


@dataclass
class SpeakerMatch:
    person_id: str | None
    name: str
    confidence: float
    audio_quality: float
    recognized: bool
    message: str = ""


class FaceRecognizer:
    """Multi-stage face detection, quality check, embedding, and matching."""

    def __init__(self, similarity_threshold: float = 0.78, min_quality: float = 15.0) -> None:
        self.similarity_threshold = similarity_threshold
        self.min_quality = min_quality
        self._detector = self._init_detector()

    @staticmethod
    def _init_detector() -> Any:
        cascade_dir = getattr(getattr(cv2, "data", None), "haarcascades", "")
        if not cascade_dir:
            return None
        cascade_path = cascade_dir + "haarcascade_frontalface_default.xml"
        cls = getattr(cv2, "CascadeClassifier", None) or getattr(getattr(cv2, "objdetect", None), "CascadeClassifier", None)
        if cls is None:
            return None
        try:
            det = cls(cascade_path)
            return det if not det.empty() else None
        except Exception:
            return None

    def detect_faces(self, frame_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []
        h, w = frame_bgr.shape[:2]
        if h < 48 or w < 48:
            return []
        if self._detector is None:
            return [(0, 0, int(w), int(h))]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY) if frame_bgr.ndim == 3 else frame_bgr
        faces = self._detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
        return [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in faces]

    def assess_quality(self, face_crop: np.ndarray) -> float:
        if face_crop is None or face_crop.size == 0:
            return 0.0
        h, w = face_crop.shape[:2]
        if h < 48 or w < 48:
            return 0.0
        gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY) if face_crop.ndim == 3 else face_crop
        if hasattr(cv2, "Laplacian"):
            return float(cv2.Laplacian(gray, cv2.CV_64F).var())
        g = gray.astype(np.float64)
        lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4.0 * g[1:-1, 1:-1]
        return float(np.var(lap))

    def compute_embedding(self, face_crop: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY) if face_crop.ndim == 3 else face_crop
        resized = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
        eq = cv2.equalizeHist(resized) if hasattr(cv2, "equalizeHist") else resized
        feats: list[float] = []
        for r in range(0, 64, 8):
            for c in range(0, 64, 8):
                cell = eq[r : r + 8, c : c + 8].astype(np.float32)
                feats.append(float(np.mean(cell)))
                feats.append(float(np.std(cell)))
        vec = np.asarray(feats, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else vec

    def enroll_from_frame(self, frame_bgr: np.ndarray, person_id: str, store: IdentityStore) -> dict[str, Any]:
        """Detect the largest face in a frame, verify quality, and store encrypted embedding."""
        boxes = self.detect_faces(frame_bgr)
        if not boxes:
            if frame_bgr is not None and frame_bgr.size > 0 and min(frame_bgr.shape[:2]) >= 48:
                boxes = [(0, 0, frame_bgr.shape[1], frame_bgr.shape[0])]
            else:
                return {"ok": False, "error": "No face detected in frame."}
        x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])
        crop = frame_bgr[y : y + h, x : x + w]
        qual = self.assess_quality(crop)
        if qual < self.min_quality:
            return {"ok": False, "error": f"Face image too blurry (quality={qual:.1f} < {self.min_quality})."}
        emb = self.compute_embedding(crop)
        fid = store.add_face_profile(person_id, emb, quality_metadata={"laplacian_var": round(qual, 2)})
        return {"ok": True, "profile_id": fid, "quality": round(qual, 2)}

    def recognize_faces(self, frame_bgr: np.ndarray, store: IdentityStore) -> list[FaceMatch]:
        boxes = self.detect_faces(frame_bgr)
        profiles = store.get_all_face_profiles()
        used_people: set[str] = set()
        results: list[FaceMatch] = []

        for (x, y, w, h) in boxes:
            crop = frame_bgr[y : y + h, x : x + w]
            qual = self.assess_quality(crop)
            if qual < self.min_quality:
                results.append(FaceMatch((x, y, w, h), None, "Unknown Person", 0.0, qual, False))
                continue

            emb = self.compute_embedding(crop)
            best_pid: str | None = None
            best_name = "Unknown Person"
            best_sim = 0.0

            for prof in profiles:
                pid = prof["person_id"]
                if pid in used_people:
                    continue
                sim = cosine_similarity(emb, prof["embedding"])
                if sim > best_sim:
                    best_sim = sim
                    best_pid = pid
                    best_name = prof["preferred_name"] or prof["full_name"]

            if best_pid and best_sim >= self.similarity_threshold:
                used_people.add(best_pid)
                store.record_recognition(best_pid, "face", best_sim)
                results.append(FaceMatch((x, y, w, h), best_pid, best_name, best_sim, qual, True))
            else:
                results.append(FaceMatch((x, y, w, h), None, "Unknown Person", best_sim, qual, False))

        return results


class SpeakerRecognizer:
    """VAD-gated spectral + prosodic voiceprint extraction and speaker matching."""

    def __init__(self, similarity_threshold: float = 0.82, min_rms: float = 0.005) -> None:
        self.similarity_threshold = similarity_threshold
        self.min_rms = min_rms

    def segment_speech_turns(self, audio: np.ndarray, sample_rate: int = 16000, frame_ms: int = 30) -> list[tuple[int, int]]:
        arr = np.asarray(audio, dtype=np.float32).flatten()
        if arr.size == 0:
            return []
        frame_len = max(1, int(sample_rate * frame_ms / 1000))
        turns: list[tuple[int, int]] = []
        in_speech = False
        start = 0
        for idx in range(0, arr.size, frame_len):
            chunk = arr[idx : idx + frame_len]
            rms = float(np.sqrt(np.mean(chunk**2))) if chunk.size else 0.0
            if rms >= self.min_rms and not in_speech:
                in_speech = True
                start = idx
            elif rms < self.min_rms and in_speech:
                in_speech = False
                if idx - start >= frame_len * 3:
                    turns.append((start, idx))
        if in_speech and arr.size - start >= frame_len * 3:
            turns.append((start, arr.size))
        return turns

    def compute_voice_embedding(self, audio_segment: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        arr = np.asarray(audio_segment, dtype=np.float32).flatten()
        if arr.size < 256:
            return np.zeros(34, dtype=np.float32)
        emphasized = np.append(arr[0], arr[1:] - 0.97 * arr[:-1])
        win = np.hanning(emphasized.size)
        spec = np.abs(np.fft.rfft(emphasized * win))
        bands = np.array_split(spec, 32)
        band_feats = [float(np.log1p(np.mean(b))) for b in bands]
        zcr = float(np.mean(np.abs(np.diff(np.signbit(arr).astype(np.float32)))))
        freqs = np.fft.rfftfreq(emphasized.size, d=1.0 / max(1, sample_rate))
        centroid = float(np.sum(freqs * spec) / (np.sum(spec) + 1e-8)) / max(1.0, sample_rate / 2.0)
        feats = np.asarray(band_feats + [zcr * 5.0, centroid * 5.0], dtype=np.float32)
        norm = float(np.linalg.norm(feats))
        return feats / norm if norm > 0 else feats

    def enroll_from_audio(self, audio_segment: np.ndarray, sample_rate: int, person_id: str, store: IdentityStore) -> dict[str, Any]:
        arr = np.asarray(audio_segment, dtype=np.float32).flatten()
        rms = float(np.sqrt(np.mean(arr**2))) if arr.size else 0.0
        if rms < self.min_rms or arr.size < int(sample_rate * 0.25):
            return {"ok": False, "error": "Voice sample too quiet or shorter than 0.25s."}
        emb = self.compute_voice_embedding(arr, sample_rate)
        vid = store.add_voice_profile(person_id, emb, quality_metadata={"rms": round(rms, 4), "sample_rate": sample_rate})
        return {"ok": True, "profile_id": vid, "rms": round(rms, 4)}

    def identify_speaker(self, audio_segment: np.ndarray, sample_rate: int, store: IdentityStore) -> SpeakerMatch:
        arr = np.asarray(audio_segment, dtype=np.float32).flatten()
        rms = float(np.sqrt(np.mean(arr**2))) if arr.size else 0.0
        if rms < self.min_rms or arr.size < int(sample_rate * 0.25):
            return SpeakerMatch(
                person_id=None,
                name="Unknown Speaker",
                confidence=0.0,
                audio_quality=rms,
                recognized=False,
                message="Audio sample too quiet or too short for reliable speaker identification.",
            )

        emb = self.compute_voice_embedding(arr, sample_rate)
        profiles = store.get_all_voice_profiles()
        best_pid: str | None = None
        best_name = "Unknown Speaker"
        best_sim = 0.0

        for prof in profiles:
            if prof["embedding"].shape != emb.shape:
                continue
            sim = cosine_similarity(emb, prof["embedding"])
            if sim > best_sim:
                best_sim = sim
                best_pid = prof["person_id"]
                best_name = prof["preferred_name"] or prof["full_name"]

        if best_pid and best_sim >= self.similarity_threshold:
            store.record_recognition(best_pid, "voice", best_sim)
            return SpeakerMatch(
                person_id=best_pid,
                name=best_name,
                confidence=best_sim,
                audio_quality=rms,
                recognized=True,
                message=f"Recognized speaker: {best_name} ({best_sim:.2f}).",
            )

        return SpeakerMatch(
            person_id=None,
            name="Unknown Speaker",
            confidence=best_sim,
            audio_quality=rms,
            recognized=False,
            message="I'm not entirely sure who is speaking. Could you please identify yourself?",
        )


class IdentityManager:
    """Coordinates face, speaker, and multimodal identity state + active user memory."""

    def __init__(self, store: IdentityStore | None = None) -> None:
        self.store = store or IdentityStore()
        self.face = FaceRecognizer()
        self.speaker = SpeakerRecognizer()
        self.face_enabled = True
        self.speaker_enabled = True
        self.mode = "balanced"

    def activate_user(self, person_id: str | None, name: str = "") -> dict[str, Any]:
        """Switch JARVIS's active persistent RAG memory namespace to the recognized user."""
        memory_manager.set_active_person(person_id, name)
        return {
            "active_person_id": person_id,
            "active_person_name": name,
            "prompt_context": memory_manager.format_memory_for_prompt(person_id=person_id),
        }

    def identify_and_bind(
        self,
        frame_bgr: np.ndarray | None = None,
        audio_segment: np.ndarray | None = None,
        sample_rate: int = 16000,
    ) -> dict[str, Any]:
        """Run face + voice recognition together and switch active memory context automatically."""
        face_matches = self.face.recognize_faces(frame_bgr, self.store) if (frame_bgr is not None and self.face_enabled) else []
        speaker_match = (
            self.speaker.identify_speaker(audio_segment, sample_rate, self.store)
            if (audio_segment is not None and self.speaker_enabled)
            else None
        )
        verdict = self.corroborate(face_matches, speaker_match)

        resolved_id: str | None = None
        resolved_name: str = ""
        if verdict["status"] == "corroborated":
            resolved_id = verdict["person_id"]
            resolved_name = verdict["name"]
        elif verdict["status"] == "speaker_only_or_off_camera":
            resolved_id = verdict["speaker_id"]
            resolved_name = verdict["speaker_name"]
        elif verdict["status"] == "face_only" and verdict.get("visible_people"):
            top = verdict["visible_people"][0]
            resolved_id = top["person_id"]
            resolved_name = top["name"]

        if resolved_id:
            self.activate_user(resolved_id, resolved_name)

        verdict["active_person_id"] = resolved_id
        verdict["active_person_name"] = resolved_name
        return verdict

    def corroborate(self, face_matches: list[FaceMatch], speaker_match: SpeakerMatch | None) -> dict[str, Any]:
        recognized_faces = [f for f in face_matches if f.recognized]
        if speaker_match and speaker_match.recognized:
            matching_face = next((f for f in recognized_faces if f.person_id == speaker_match.person_id), None)
            if matching_face:
                return {
                    "status": "corroborated",
                    "person_id": speaker_match.person_id,
                    "name": speaker_match.name,
                    "face_confidence": matching_face.confidence,
                    "voice_confidence": speaker_match.confidence,
                }
            return {
                "status": "speaker_only_or_off_camera",
                "speaker_id": speaker_match.person_id,
                "speaker_name": speaker_match.name,
                "visible_people": [f.name for f in recognized_faces],
            }
        if recognized_faces:
            return {
                "status": "face_only",
                "visible_people": [
                    {"person_id": f.person_id, "name": f.name, "confidence": f.confidence}
                    for f in recognized_faces
                ],
            }
        return {"status": "unknown"}

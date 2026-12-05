"""
core/identity_engine.py — Face recognition, speaker identification & multimodal identity manager.

Cross-platform CPU-first implementation using OpenCV + NumPy + SciPy
(all in requirements.txt), with clean interfaces so ONNX Runtime models
can be plugged in without changing callers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from core.identity_store import IdentityStore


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
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._detector = cv2.CascadeClassifier(cascade_path)

    def detect_faces(self, frame_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []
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
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    def compute_embedding(self, face_crop: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY) if face_crop.ndim == 3 else face_crop
        resized = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
        eq = cv2.equalizeHist(resized)
        # 8x8 grid of 8x8 cells -> mean & std per cell (128-dim descriptor)
        feats: list[float] = []
        for r in range(0, 64, 8):
            for c in range(0, 64, 8):
                cell = eq[r : r + 8, c : c + 8].astype(np.float32)
                feats.append(float(np.mean(cell)))
                feats.append(float(np.std(cell)))
        vec = np.asarray(feats, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else vec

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
    """VAD-gated spectral voiceprint extraction, diarization, and speaker matching."""

    def __init__(self, similarity_threshold: float = 0.82, min_rms: float = 0.005) -> None:
        self.similarity_threshold = similarity_threshold
        self.min_rms = min_rms

    def segment_speech_turns(self, audio: np.ndarray, sample_rate: int = 16000, frame_ms: int = 30) -> list[tuple[int, int]]:
        """Energy-based VAD returning (start_sample, end_sample) speech turns."""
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
            return np.zeros(32, dtype=np.float32)
        # Windowed FFT magnitude spectrum binned into 32 log-spaced/linear bands
        win = np.hanning(arr.size)
        spec = np.abs(np.fft.rfft(arr * win))
        bands = np.array_split(spec, 32)
        feats = np.asarray([float(np.log1p(np.mean(b))) for b in bands], dtype=np.float32)
        norm = float(np.linalg.norm(feats))
        return feats / norm if norm > 0 else feats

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
    """Coordinates face, speaker, and multimodal identity state."""

    def __init__(self, store: IdentityStore | None = None) -> None:
        self.store = store or IdentityStore()
        self.face = FaceRecognizer()
        self.speaker = SpeakerRecognizer()
        self.face_enabled = True
        self.speaker_enabled = True
        self.mode = "balanced"  # low_resource | balanced | high_accuracy

    def corroborate(self, face_matches: list[FaceMatch], speaker_match: SpeakerMatch | None) -> dict[str, Any]:
        """Combine face + voice evidence without assuming the visible person is the speaker."""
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
                "visible_people": [{"person_id": f.person_id, "name": f.name, "confidence": f.confidence} for f in recognized_faces],
            }
        return {"status": "unknown"}

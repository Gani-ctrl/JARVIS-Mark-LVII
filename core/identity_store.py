"""
core/identity_store.py — Persistent, encrypted-at-rest biometric & identity database.

Stores structured identity records separately from conversational history:
- people: id, full_name, preferred_name, relationship, created_at, updated_at
- face_profiles: id, person_id, encrypted_embedding, model_version, quality_metadata, consent_status
- voice_profiles: id, person_id, encrypted_embedding, model_version, quality_metadata, consent_status
- personal_preferences: person_id, preference_key, preference_value
- recognition_history: person_id, recognition_type, confidence, timestamp, retention_expiry

Embeddings are encrypted using Fernet (AES-128-CBC + HMAC-SHA256) with a local
key stored in config/.identity_key (0600 permissions on POSIX).
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from cryptography.fernet import Fernet


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class IdentityStore:
    """SQLite-backed persistent identity and biometric profile store."""

    def __init__(self, db_path: str | Path = "memory/identities.db", key_path: str | Path = "config/.identity_key") -> None:
        self.db_path = Path(db_path)
        self.key_path = Path(key_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet = Fernet(self._load_or_create_key())
        self._init_db()

    def _load_or_create_key(self) -> bytes:
        if self.key_path.exists():
            return self.key_path.read_bytes().strip()
        key = Fernet.generate_key()
        self.key_path.write_bytes(key)
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass
        return key

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS people (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    preferred_name TEXT NOT NULL,
                    relationship TEXT DEFAULT '',
                    consent_status TEXT NOT NULL DEFAULT 'granted',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS face_profiles (
                    id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                    encrypted_embedding BLOB NOT NULL,
                    model_version TEXT NOT NULL,
                    quality_metadata TEXT NOT NULL,
                    consent_status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS voice_profiles (
                    id TEXT PRIMARY KEY,
                    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                    encrypted_embedding BLOB NOT NULL,
                    model_version TEXT NOT NULL,
                    quality_metadata TEXT NOT NULL,
                    consent_status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS personal_preferences (
                    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                    preference_key TEXT NOT NULL,
                    preference_value TEXT NOT NULL,
                    PRIMARY KEY (person_id, preference_key)
                );
                CREATE TABLE IF NOT EXISTS recognition_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                    recognition_type TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    retention_expiry TEXT NOT NULL
                );
                """
            )

    def _encrypt_embedding(self, vec: np.ndarray) -> bytes:
        arr = np.asarray(vec, dtype=np.float32).tolist()
        return self._fernet.encrypt(json.dumps(arr).encode("utf-8"))

    def _decrypt_embedding(self, blob: bytes) -> np.ndarray:
        raw = self._fernet.decrypt(blob).decode("utf-8")
        return np.asarray(json.loads(raw), dtype=np.float32)

    def register_person(
        self,
        full_name: str,
        preferred_name: str = "",
        relationship: str = "",
        consent_status: str = "granted",
    ) -> str:
        if consent_status != "granted":
            raise PermissionError("Explicit consent is required before registering an identity.")
        pid = str(uuid.uuid4())
        now = _utc_now_iso()
        pref = preferred_name.strip() or full_name.strip().split()[0]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO people (id, full_name, preferred_name, relationship, consent_status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (pid, full_name.strip(), pref, relationship.strip(), consent_status, now, now),
            )
        return pid

    def get_person(self, person_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            return dict(row) if row else None

    def list_people(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM people ORDER BY full_name ASC").fetchall()
            return [dict(r) for r in rows]

    def update_person(self, person_id: str, **fields: str) -> bool:
        allowed = {"full_name", "preferred_name", "relationship", "consent_status"}
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            return False
        updates["updated_at"] = _utc_now_iso()
        cols = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [person_id]
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE people SET {cols} WHERE id = ?", vals)
            return cur.rowcount > 0

    def delete_person(self, person_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
            return cur.rowcount > 0

    def add_face_profile(
        self,
        person_id: str,
        embedding: np.ndarray,
        model_version: str = "opencv-lbp-v1",
        quality_metadata: dict[str, Any] | None = None,
        consent_status: str = "granted",
    ) -> str:
        if consent_status != "granted":
            raise PermissionError("Explicit consent is required to store a face profile.")
        fid = str(uuid.uuid4())
        enc = self._encrypt_embedding(embedding)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO face_profiles (id, person_id, encrypted_embedding, model_version, quality_metadata, consent_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (fid, person_id, enc, model_version, json.dumps(quality_metadata or {}), consent_status, _utc_now_iso()),
            )
        return fid

    def get_all_face_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT fp.id, fp.person_id, fp.encrypted_embedding, fp.model_version, fp.quality_metadata,
                       p.full_name, p.preferred_name
                FROM face_profiles fp
                JOIN people p ON p.id = fp.person_id
                WHERE fp.consent_status = 'granted'
                """
            ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "profile_id": r["id"],
                    "person_id": r["person_id"],
                    "full_name": r["full_name"],
                    "preferred_name": r["preferred_name"],
                    "model_version": r["model_version"],
                    "embedding": self._decrypt_embedding(r["encrypted_embedding"]),
                }
            )
        return out

    def remove_face_profiles(self, person_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM face_profiles WHERE person_id = ?", (person_id,))
            return cur.rowcount

    def add_voice_profile(
        self,
        person_id: str,
        embedding: np.ndarray,
        model_version: str = "spectral-mfcc-v1",
        quality_metadata: dict[str, Any] | None = None,
        consent_status: str = "granted",
    ) -> str:
        if consent_status != "granted":
            raise PermissionError("Explicit consent is required to store a voice profile.")
        vid = str(uuid.uuid4())
        enc = self._encrypt_embedding(embedding)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO voice_profiles (id, person_id, encrypted_embedding, model_version, quality_metadata, consent_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (vid, person_id, enc, model_version, json.dumps(quality_metadata or {}), consent_status, _utc_now_iso()),
            )
        return vid

    def get_all_voice_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT vp.id, vp.person_id, vp.encrypted_embedding, vp.model_version, vp.quality_metadata,
                       p.full_name, p.preferred_name
                FROM voice_profiles vp
                JOIN people p ON p.id = vp.person_id
                WHERE vp.consent_status = 'granted'
                """
            ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "profile_id": r["id"],
                    "person_id": r["person_id"],
                    "full_name": r["full_name"],
                    "preferred_name": r["preferred_name"],
                    "model_version": r["model_version"],
                    "embedding": self._decrypt_embedding(r["encrypted_embedding"]),
                }
            )
        return out

    def remove_voice_profiles(self, person_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM voice_profiles WHERE person_id = ?", (person_id,))
            return cur.rowcount

    def record_recognition(self, person_id: str, recognition_type: str, confidence: float, retention_days: int = 30) -> None:
        now = datetime.now(timezone.utc)
        expiry = now + timedelta(days=retention_days)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO recognition_history (person_id, recognition_type, confidence, timestamp, retention_expiry)
                VALUES (?, ?, ?, ?, ?)
                """,
                (person_id, recognition_type, float(confidence), now.isoformat(), expiry.isoformat()),
            )

    def clear_history(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM recognition_history")
            return cur.rowcount

    def export_identity_data(self) -> dict[str, Any]:
        """Export non-raw identity metadata (excludes raw biometric blobs)."""
        return {
            "exported_at": _utc_now_iso(),
            "people": self.list_people(),
        }

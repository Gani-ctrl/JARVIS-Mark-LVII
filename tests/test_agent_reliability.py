"""Unit tests for agent reliability modules (Sections 1, 4, 8, 9)."""
from __future__ import annotations

import tempfile
from pathlib import Path

from actions.youtube_control import parse_timestamp
from core.updater import is_newer_version, parse_semver, verify_sha256
from core.win_resolver import APP_ALIASES
from memory import face_store


def test_app_aliases():
    assert APP_ALIASES["chrome"] == "chrome.exe"
    assert APP_ALIASES["whatsapp"] == "WhatsApp"


def test_parse_timestamp():
    assert parse_timestamp("6:10") == 370
    assert parse_timestamp("1:02:03") == 3723
    assert parse_timestamp("6 minutes 10 seconds") == 370
    assert parse_timestamp("45s") == 45
    assert parse_timestamp("invalid") is None


def test_updater_semver_and_sha256(tmp_path: Path):
    assert parse_semver("v0.6.2") == (0, 6, 2)
    assert is_newer_version("0.7.0", "0.6.1") is True
    assert is_newer_version("0.6.1", "0.6.1") is False
    p = tmp_path / "sample.bin"
    p.write_bytes(b"jarvis")
    import hashlib
    expected = hashlib.sha256(b"jarvis").hexdigest()
    assert verify_sha256(p, expected) is True
    assert verify_sha256(p, "0" * 64) is False


def test_face_memory_roundtrip(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(face_store, "get_memory_dir", lambda: tmp_path)
    assert face_store.recognize_face([1.0, 0.0, 0.0])["ok"] is False
    face_store.enroll_face("Mohit", [1.0, 0.0, 0.0])
    res = face_store.recognize_face([0.99, 0.05, 0.0])
    assert res["ok"] is True and res["match"] == "Mohit"
    assert face_store.forget_face("Mohit") is True
    assert face_store.recognize_face([1.0, 0.0, 0.0])["ok"] is False

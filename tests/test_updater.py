"""
tests/test_updater.py — Security and functional tests for core/updater.py.
"""

from __future__ import annotations

import base64
import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.updater import ReleaseManifest, UpdateManager, UpdateVerificationError


class TestUpdaterSecurity(unittest.TestCase):
    def setUp(self):
        self.priv = Ed25519PrivateKey.generate()
        self.pub_bytes = self.priv.public_key().public_bytes_raw()
        self.tmp = tempfile.TemporaryDirectory()
        self.ver_file = Path(self.tmp.name) / "VERSION"
        self.ver_file.write_text("1.0.0\n", encoding="utf-8")
        self.state_file = Path(self.tmp.name) / "updater_state.json"
        self.mgr = UpdateManager(
            version_file=self.ver_file,
            state_file=self.state_file,
            pinned_public_key_bytes=self.pub_bytes,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _signed_manifest(self, **overrides) -> ReleaseManifest:
        future = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        defaults = dict(
            product="JARVIS",
            version="1.1.0",
            channel="stable",
            release_date=datetime.now(timezone.utc).isoformat(),
            expires_at=future,
            os_name="Linux",
            arch="x64",
            min_supported_version="1.0.0",
            download_url="https://example.com/jarvis-1.1.0.deb",
            sha256="0" * 64,
            size_bytes=1024,
            publisher="JARVIS Publisher",
        )
        defaults.update(overrides)
        m = ReleaseManifest(**defaults)
        if "signature_b64" not in overrides:
            m.signature_b64 = base64.b64encode(self.priv.sign(m.canonical_payload())).decode("ascii")
        return m

    def test_valid_signed_manifest_accepted(self):
        m = self._signed_manifest()
        status = self.mgr.evaluate_manifest(m)
        self.assertEqual(status, "update_available")

    def test_tampered_manifest_rejected(self):
        m = self._signed_manifest()
        m.download_url = "https://evil.example.com/malware.deb"
        with self.assertRaises(UpdateVerificationError):
            self.mgr.evaluate_manifest(m)

    def test_expired_manifest_rejected(self):
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        m = self._signed_manifest(expires_at=past)
        with self.assertRaises(UpdateVerificationError):
            self.mgr.evaluate_manifest(m)

    def test_downgrade_attack_rejected(self):
        m = self._signed_manifest(version="0.9.0")
        with self.assertRaises(UpdateVerificationError):
            self.mgr.evaluate_manifest(m)

    def test_sha256_mismatch_rejected(self):
        art = Path(self.tmp.name) / "jarvis.deb"
        art.write_bytes(b"valid-package-bytes")
        good_hash = hashlib.sha256(b"valid-package-bytes").hexdigest()
        self.mgr.verify_artifact_sha256(art, good_hash)
        with self.assertRaises(UpdateVerificationError):
            self.mgr.verify_artifact_sha256(art, "f" * 64)

    def test_rollback_records_history(self):
        self.mgr.state["previous_version"] = "0.9.5"
        msg = self.mgr.record_rollback("1.0.0", "Startup health check failed")
        self.assertIn("0.9.5", msg)
        self.assertEqual(self.mgr.state["history"][-1]["status"], "rolled_back")


if __name__ == "__main__":
    unittest.main()

"""Encryption key management for settings at rest."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet

from .exceptions import KeyManagementError


class KeyManager:
    def __init__(self, key_path: Path):
        self.key_path = Path(key_path)

    def load_or_create(self) -> bytes:
        try:
            if self.key_path.exists():
                raw = self.key_path.read_bytes().strip()
                if raw:
                    Fernet(raw)  # validate
                    return raw
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            raw = Fernet.generate_key()
            self.key_path.write_bytes(raw)
            try:
                os.chmod(self.key_path, 0o600)
            except OSError:
                pass
            return raw
        except Exception as exc:
            raise KeyManagementError("unable to load or create encryption key") from exc

    def fernet(self):
        from cryptography.fernet import Fernet

        return Fernet(self.load_or_create())

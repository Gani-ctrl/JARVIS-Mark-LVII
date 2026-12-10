"""Encrypted, thread-safe settings store."""

from __future__ import annotations

import json
import os
import threading
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from .exceptions import CorruptionError, StorageError, ValidationError
from .schema import SettingsSchema
from .security import KeyManager


class SettingsStore:
    def __init__(self, schema: SettingsSchema, path: Path, key_path: Path):
        self.schema = schema
        self.path = Path(path)
        self.key_manager = KeyManager(key_path)
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = schema.defaults()
        self.load()

    def _fernet(self):
        return self.key_manager.fernet()

    def load(self) -> Dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                self._data = self.schema.defaults()
                return dict(self._data)
            try:
                raw = self.path.read_bytes()
                plain = self._fernet().decrypt(raw)
                obj = json.loads(plain.decode("utf-8"))
            except Exception as exc:
                # Corrupted/invalid -> quarantine and fall back to defaults
                try:
                    backup = self.path.with_suffix(self.path.suffix + ".corrupt")
                    self.path.replace(backup)
                except OSError:
                    pass
                self._data = self.schema.defaults()
                raise CorruptionError("settings file corrupted; reset to defaults") from exc
            ok, errors = self.schema.validate(obj)
            if not ok:
                self._data = self.schema.defaults()
                raise ValidationError(errors)
            self._data = self.schema.coerce(obj)
            return dict(self._data)

    def save(self) -> None:
        with self._lock:
            ok, errors = self.schema.validate(self._data)
            if not ok:
                raise ValidationError(errors)
            payload = json.dumps(self._data, sort_keys=True).encode("utf-8")
            token = self._fernet().encrypt(payload)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(token)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except Exception as exc:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise StorageError("failed to persist settings") from exc

    def get(self, key: str) -> Any:
        with self._lock:
            if key not in self.schema.fields:
                raise KeyError(key)
            return self._data.get(key, self.schema.fields[key].default)

    def get_all(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if key not in self.schema.fields:
                raise ValidationError([f"{key}: unknown setting"])
            candidate = dict(self._data)
            candidate[key] = value
            ok, errors = self.schema.validate(candidate)
            if not ok:
                raise ValidationError(errors)
            self._data = candidate
            self.save()

    def update(self, settings: Dict[str, Any]) -> None:
        with self._lock:
            candidate = dict(self._data)
            candidate.update(settings or {})
            ok, errors = self.schema.validate(candidate)
            if not ok:
                raise ValidationError(errors)
            self._data = candidate
            self.save()

    def reset(self, key: str) -> None:
        with self._lock:
            if key not in self.schema.fields:
                raise ValidationError([f"{key}: unknown setting"])
            self._data[key] = self.schema.fields[key].default
            self.save()

    def reset_all(self) -> None:
        with self._lock:
            self._data = self.schema.defaults()
            self.save()

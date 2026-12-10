"""Profile management for settings."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict

from .exceptions import SettingsError, ValidationError
from .schema import SettingsSchema
from .store import SettingsStore


BUILTIN_PROFILES: Dict[str, Dict[str, Any]] = {
    "work": {"count": 3, "mode": "a"},
    "gaming": {"count": 10, "mode": "a"},
    "dev": {"count": 5, "mode": "b"},
}


class ProfileManager:
    def __init__(self, store: SettingsStore, state_path: Path):
        self.store = store
        self.schema = store.schema
        self.state_path = Path(state_path)
        self._lock = threading.RLock()
        self._custom: Dict[str, Dict[str, Any]] = {}
        self._active = "work"
        self._load_state()

    def _load_state(self) -> None:
        if not self.state_path.exists():
            return
        try:
            obj = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                if isinstance(obj.get("custom"), dict):
                    for k, v in obj["custom"].items():
                        if isinstance(v, dict):
                            ok, _ = self.schema.validate(v)
                            if ok:
                                self._custom[k] = dict(v)
                if obj.get("active") in self.list_profiles() or obj.get("active") in self._custom:
                    self._active = obj["active"]
        except Exception:
            # corrupted state -> ignore, defaults
            pass

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"active": self._active, "custom": self._custom}
        self.state_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")

    def list_profiles(self) -> list:
        return ["work", "gaming", "dev"] + sorted(self._custom.keys())

    def get_profile(self, name: str) -> Dict[str, Any]:
        if name in BUILTIN_PROFILES:
            return dict(BUILTIN_PROFILES[name])
        if name in self._custom:
            return dict(self._custom[name])
        raise KeyError(name)

    def get_active_profile(self) -> str:
        with self._lock:
            return self._active

    def switch_profile(self, name: str) -> bool:
        with self._lock:
            try:
                settings = self.get_profile(name)
            except KeyError:
                return False
            candidate = self.schema.coerce(settings)
            ok, errors = self.schema.validate(candidate)
            if not ok:
                return False
            # merge with defaults for full settings
            full = self.schema.defaults()
            full.update(candidate)
            ok2, errors2 = self.schema.validate(full)
            if not ok2:
                return False
            prev_active = self._active
            prev_settings = self.store.get_all()
            try:
                self.store.update(full)
                self._active = name
                self._save_state()
            except Exception:
                # rollback
                try:
                    self.store.update(prev_settings)
                except Exception:
                    pass
                self._active = prev_active
                return False
            return True

    def create_custom_profile(self, name: str, settings: Dict[str, Any]) -> bool:
        if name in BUILTIN_PROFILES:
            return False
        if not isinstance(settings, dict):
            return False
        candidate = self.schema.coerce(settings)
        ok, _ = self.schema.validate(candidate)
        if not ok:
            return False
        with self._lock:
            self._custom[name] = dict(candidate)
            try:
                self._save_state()
            except Exception:
                self._custom.pop(name, None)
                return False
            return True

    def delete_custom_profile(self, name: str) -> bool:
        if name in BUILTIN_PROFILES:
            return False
        with self._lock:
            if name not in self._custom:
                return False
            del self._custom[name]
            if self._active == name:
                self._active = "work"
            try:
                self._save_state()
            except Exception:
                return False
            return True

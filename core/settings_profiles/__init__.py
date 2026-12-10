"""Settings and profiles module (Phase 1: encrypted settings + schema)."""

from .exceptions import (
    CorruptionError,
    KeyManagementError,
    SettingsError,
    StorageError,
    ValidationError,
)
from .schema import Field, SettingsSchema
from .store import SettingsStore
from .profiles import ProfileManager, BUILTIN_PROFILES
from .reloader import SettingsReloader

__all__ = [
    "SettingsStore",
    "ProfileManager",
    "SettingsReloader",
    "SettingsSchema",
    "Field",
    "SettingsError",
    "ValidationError",
    "StorageError",
    "CorruptionError",
    "KeyManagementError",
]

"""Exceptions for the settings and profiles module."""


class SettingsError(Exception):
    """Base class for all settings module errors."""


class ValidationError(SettingsError):
    """Raised when settings fail schema validation."""

    def __init__(self, errors):
        self.errors = list(errors) if errors is not None else []
        super().__init__("; ".join(self.errors) if self.errors else "invalid settings")


class StorageError(SettingsError):
    """Raised on filesystem or persistence failures."""


class CorruptionError(StorageError):
    """Raised when a stored settings file cannot be decoded or decrypted."""


class KeyManagementError(SettingsError):
    """Raised when an encryption key cannot be loaded or created."""

"""Schema definition and validation for settings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Field:
    name: str
    type: type
    default: Any = None
    required: bool = False
    allowed: Optional[List[Any]] = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    description: str = ""


@dataclass
class SettingsSchema:
    fields: Dict[str, Field] = field(default_factory=dict)
    allow_unknown: bool = False

    def defaults(self) -> Dict[str, Any]:
        return {name: f.default for name, f in self.fields.items()}

    def validate(self, data: Any) -> Tuple[bool, List[str]]:
        errors: List[str] = []
        if not isinstance(data, dict):
            return False, ["settings must be an object"]

        # required + type checks
        for name, f in self.fields.items():
            if name not in data:
                if f.required:
                    errors.append(f"{name}: required")
                continue
            val = data[name]
            if f.type is bool:
                if not isinstance(val, bool):
                    errors.append(f"{name}: expected bool")
            elif f.type is int:
                if not isinstance(val, int) or isinstance(val, bool):
                    errors.append(f"{name}: expected int")
            else:
                if not isinstance(val, f.type):
                    errors.append(f"{name}: expected {f.type.__name__}")
            if errors and any(e.startswith(f"{name}:") for e in errors):
                continue
            if f.allowed is not None and val not in f.allowed:
                errors.append(f"{name}: value not allowed")
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if f.minimum is not None and val < f.minimum:
                    errors.append(f"{name}: below minimum {f.minimum}")
                if f.maximum is not None and val > f.maximum:
                    errors.append(f"{name}: above maximum {f.maximum}")

        if not self.allow_unknown:
            for key in data:
                if key not in self.fields:
                    errors.append(f"{key}: unknown setting")

        return len(errors) == 0, errors

    def coerce(self, data: Dict[str, Any]) -> Dict[str, Any]:
        out = self.defaults()
        out.update(data or {})
        return out

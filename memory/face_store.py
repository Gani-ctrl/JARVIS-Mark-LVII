"""Persistent face & identity memory stored in %APPDATA%\\Jarvis\\memory (Section 8)."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from core.paths import get_memory_dir

SCHEMA_VERSION = 1


def _store_path() -> Path:
    return get_memory_dir() / "faces.json"


def _cosine_distance(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 1.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 1.0
    return 1.0 - (dot / (na * nb))


def load_faces() -> dict[str, Any]:
    path = _store_path()
    if not path.exists():
        return {"version": SCHEMA_VERSION, "people": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "people" in data:
            return data
    except Exception:
        pass
    return {"version": SCHEMA_VERSION, "people": {}}


def save_faces(data: dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def enroll_face(name: str, embedding: list[float]) -> dict[str, Any]:
    data = load_faces()
    samples = data["people"].setdefault(name, [])
    samples.append([float(x) for x in embedding])
    save_faces(data)
    return {"ok": True, "name": name, "samples": len(samples)}


def recognize_face(embedding: list[float], threshold: float = 0.35) -> dict[str, Any]:
    data = load_faces()
    best_name = None
    best_dist = 1.0
    for name, samples in data.get("people", {}).items():
        for sample in samples:
            d = _cosine_distance(embedding, sample)
            if d < best_dist:
                best_dist = d
                best_name = name
    if best_name is not None and best_dist <= threshold:
        return {"ok": True, "match": best_name, "distance": round(best_dist, 4)}
    return {"ok": False, "match": None, "distance": round(best_dist, 4)}


def forget_face(name: str) -> bool:
    data = load_faces()
    if name in data.get("people", {}):
        del data["people"][name]
        save_faces(data)
        return True
    return False

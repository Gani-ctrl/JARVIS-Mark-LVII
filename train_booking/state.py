"""Stage state persistence so a run can resume exactly where it stopped."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

# Ordered pipeline stages.
STAGES = [
    "intent", "stations", "search", "availability", "login_handoff",
    "passengers", "recheck", "payment", "pnr", "itinerary",
]


@dataclass
class BookingState:
    run_id: str
    intent: dict = field(default_factory=dict)
    origin_code: str = ""
    dest_code: str = ""
    results: list = field(default_factory=list)
    chosen_train: dict = field(default_factory=dict)
    availability: dict = field(default_factory=dict)
    passengers: list = field(default_factory=list)
    fare: dict = field(default_factory=dict)
    pnr: str = ""
    itinerary_path: str = ""
    stage: str = "intent"
    updated_at: float = field(default_factory=time.time)

    @property
    def stage_index(self) -> int:
        try:
            return STAGES.index(self.stage)
        except ValueError:
            return 0

    def next_stage(self) -> str | None:
        i = self.stage_index
        return STAGES[i + 1] if i + 1 < len(STAGES) else None

    def advance(self) -> None:
        nxt = self.next_stage()
        if nxt:
            self.stage = nxt
            self.updated_at = time.time()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BookingState":
        known = {f for f in cls.__dataclass_fields__}
        state = cls(**{k: v for k, v in data.items() if k in known})
        if state.stage == "results":   # legacy stage name
            state.stage = "search"
        return state


class StateStore:
    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, run_id: str) -> Path:
        return self.base_dir / run_id / "state.json"

    def save(self, state: BookingState) -> Path:
        run_dir = self.base_dir / state.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = self.path_for(state.run_id)
        path.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")
        return path

    def load(self, run_id: str) -> BookingState | None:
        path = self.path_for(run_id)
        if not path.exists():
            return None
        try:
            return BookingState.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            return None

    def latest(self) -> BookingState | None:
        states = []
        for p in self.base_dir.glob("*/state.json"):
            try:
                states.append((p.stat().st_mtime, p.parent.name))
            except OSError:
                continue
        if not states:
            return None
        states.sort(reverse=True)
        return self.load(states[0][1])


def new_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{int(time.time())}"

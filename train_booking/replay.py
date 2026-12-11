"""Replay log: one JSON line + one screenshot per step under replay/<run_id>/."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class ReplayLogger:
    def __init__(self, base_dir: Path | str, run_id: str):
        self.run_dir = Path(base_dir) / run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.run_dir / "log.jsonl"
        # Resume-safe: continue numbering after existing screenshots so a
        # --resume run never overwrites earlier step_NN.png files.
        self._step = len(list(self.run_dir.glob("step_*.png")))

    @property
    def screenshots(self) -> list[Path]:
        return sorted(self.run_dir.glob("step_*.png"))

    def step(self, name: str, detail: Any = None, screenshot: bytes | None = None,
             page=None) -> dict:
        """Record one pipeline step.

        `screenshot` may be raw PNG bytes; if `page` (a Playwright Page) is
        given, a screenshot is taken from it when `screenshot` is None.
        """
        self._step += 1
        entry = {
            "step": self._step,
            "name": name,
            "detail": detail,
            "ts": time.time(),
        }
        png = screenshot
        if png is None and page is not None:
            try:
                png = page.screenshot(type="png")
            except Exception:
                png = None
        if png is not None:
            shot = self.run_dir / f"step_{self._step:02d}.png"
            shot.write_bytes(png)
            entry["screenshot"] = shot.name
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry

    def read_log(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in
                self.log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

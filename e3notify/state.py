from __future__ import annotations

import json
import os
import time
from pathlib import Path

# Keys not observed for this many days are dropped so the file doesn't grow forever.
PRUNE_AFTER_DAYS = 60


def _today() -> int:
    # Day granularity keeps state.json small and stable between runs.
    return int(time.time() // 86400)


class State:
    def __init__(self, path: Path, seen: dict[str, int], baselined: bool, meta: dict | None = None):
        self.path = path
        self.seen = seen  # key -> last day it was observed
        self.baselined = baselined  # False until the first successful run has recorded what already exists
        self.meta = meta or {}  # run bookkeeping, e.g. fail_streak

    @property
    def is_new(self) -> bool:
        return not self.baselined

    @classmethod
    def load(cls, path: Path) -> "State":
        if not path.exists():
            return cls(path, {}, baselined=False)
        data = json.loads(path.read_text(encoding="utf-8"))
        # Files written before the flag existed were always baselined.
        return cls(path, dict(data.get("seen", {})), bool(data.get("baselined", True)), dict(data.get("meta", {})))

    def has(self, key: str) -> bool:
        return key in self.seen

    def has_prefix(self, prefix: str) -> bool:
        return any(k.startswith(prefix) for k in self.seen)

    def mark(self, key: str) -> None:
        self.seen[key] = _today()

    def touch(self, key: str) -> None:
        if key in self.seen:
            self.seen[key] = _today()

    def save(self) -> None:
        cutoff = _today() - PRUNE_AFTER_DAYS
        self.seen = {k: d for k, d in self.seen.items() if d >= cutoff}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"version": 1, "baselined": self.baselined, "meta": self.meta, "seen": dict(sorted(self.seen.items()))},
                ensure_ascii=False, indent=1,
            ) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

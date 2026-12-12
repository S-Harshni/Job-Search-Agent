from __future__ import annotations

import time
from typing import Any

USER_AGENT = "jobfit-agent/1.0 (+https://github.com/S-Harshni/Job-Search-Agent)"


class SourceError(RuntimeError):
    """A source failed; the message is shown in the progress feed."""


class TTLCache:
    """Tiny in-process cache so public APIs are not called more often than their terms ask."""

    def __init__(self, ttl_seconds: float):
        self.ttl = ttl_seconds
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < self.ttl:
            return hit[1]
        return None

    def set(self, key: str, value: Any) -> None:
        self._data[key] = (time.monotonic(), value)

    def clear(self) -> None:
        self._data.clear()

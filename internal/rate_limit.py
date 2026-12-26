import threading
from collections import deque
from time import monotonic
from typing import Hashable


class SlidingWindowRateLimiter:
    def __init__(self, limit: int = 3, window_seconds: int = 60, max_keys: int = 10_000):
        self.limit = max(1, int(limit))
        self.window_seconds = max(1, int(window_seconds))
        self.max_keys = max(100, int(max_keys))
        self._lock = threading.Lock()
        self._events: dict[Hashable, deque[float]] = {}

    def _prune_stale_keys(self, now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        stale_keys = [k for k, ev in self._events.items() if not ev or ev[-1] < cutoff]
        for k in stale_keys:
            self._events.pop(k, None)
        # If still over capacity, evict oldest entries (insertion order)
        while len(self._events) >= self.max_keys:
            oldest_key = next(iter(self._events))
            self._events.pop(oldest_key, None)

    def allow(self, key: Hashable, limit: int | None = None, window_seconds: int | None = None) -> tuple[bool, float]:
        eff_limit = max(1, int(self.limit if limit is None else limit))
        eff_window = max(1, int(self.window_seconds if window_seconds is None else window_seconds))

        with self._lock:
            now = monotonic()
            cutoff = now - eff_window
            events = self._events.get(key)

            if events is not None:
                while events and events[0] < cutoff:
                    events.popleft()
                if not events:
                    self._events.pop(key, None)
                    events = None

            if events is not None and len(events) >= eff_limit:
                retry_after = eff_window - (now - events[0])
                return False, max(0.0, retry_after)

            if events is None:
                if len(self._events) >= self.max_keys:
                    self._prune_stale_keys(now, eff_window)
                events = deque()
                self._events[key] = events

            events.append(now)
            return True, 0.0

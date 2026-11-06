"""Request pacing, shared by the live sources.

Both live clients (OpenFoodFacts, generic web) pace at 1 req/s, and
both used to implement that with the same copy-pasted module global
(``_last_call`` + ``_pace()``). One place now: a small thread-safe
``Pacer`` per client, so a future threaded backfill cannot burst
past the limit through two globals that do not know each other.

Pacing lives in the client, never in callers — every caller inherits
it, and a hit rate measured while throttled is still labelled
``degraded`` by the caller's own rules, not by this module.
"""

from __future__ import annotations

import threading
import time


class Pacer:
    """Enforce a minimum interval between calls, thread-safely."""

    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval = min_interval_seconds
        self._lock = threading.Lock()
        self._last_call: float = 0.0

    def wait(self) -> None:
        """Sleep until ``min_interval`` has passed since the last call."""
        with self._lock:
            now = time.monotonic()
            delay = self._min_interval - (now - self._last_call)
            if delay > 0:
                time.sleep(delay)
            self._last_call = time.monotonic()

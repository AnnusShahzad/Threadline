"""Pace transform runs per data source.

One source must not flood its provider, so runs that share a source ID wait
for each other. The clock is monotonic, so a wall-clock change cannot break
the pacing.
"""

from __future__ import annotations

import asyncio
import time

DEFAULT_INTERVAL_SECONDS = 1.0


class SourceRateLimiter:
    """Space out runs that share a source ID."""

    def __init__(self, interval_seconds: float = DEFAULT_INTERVAL_SECONDS) -> None:
        self._interval = interval_seconds
        self._reserved_until: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, source_id: str) -> None:
        """Wait until this source may start another run."""
        async with self._lock:
            now = time.monotonic()
            start_at = max(now, self._reserved_until.get(source_id, now))
            self._reserved_until[source_id] = start_at + self._interval
        delay = start_at - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)

"""Injectable clock so scheduler tests are deterministic."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def perf(self) -> float:
        """Monotonic seconds for measuring durations."""
        return time.perf_counter()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class FakeClock(Clock):
    """Manually advanced clock. sleep() advances time instantly and yields once."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 1, 1, tzinfo=UTC)
        self._perf = 0.0

    def now(self) -> datetime:
        return self._now

    def perf(self) -> float:
        return self._perf

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)
        self._perf += seconds

    async def sleep(self, seconds: float) -> None:
        self.advance(seconds)
        await asyncio.sleep(0)

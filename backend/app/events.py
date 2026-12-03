"""In-process pub/sub feeding the SSE endpoint."""

from __future__ import annotations

import asyncio
import json
from typing import Any


class EventBus:
    def __init__(self, queue_size: int = 500) -> None:
        self._subs: set[asyncio.Queue[str]] = set()
        self._queue_size = queue_size

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=self._queue_size)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subs.discard(q)

    def publish(self, event: str, data: Any) -> int:
        """Send to all subscribers; slow subscribers drop messages instead of blocking."""
        payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
        delivered = 0
        for q in list(self._subs):
            try:
                q.put_nowait(payload)
                delivered += 1
            except asyncio.QueueFull:
                pass
        return delivered

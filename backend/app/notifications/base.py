"""Notification channels: LocalNotifier (SSE → browser) and TelegramService (notifications/telegram.py),
combined by MultiNotifier. Every channel only queues; none may block the scan path."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

from app.clock import Clock, iso
from app.db import Database
from app.events import EventBus


class Notifier(ABC):
    name: str

    @abstractmethod
    def dispatch(self, events: list[dict[str, Any]]) -> str | None:
        """Hand events to the channel without blocking the worker. Returns dispatch timestamp."""


class LocalNotifier(Notifier):
    """Publishes `alert` events to connected dashboards; the browser shows the desktop
    notification and plays the sound. If no dashboard is connected, the event stays unread in
    the database and is shown when the dashboard opens (alert_clients = 0)."""

    name = "local"

    def __init__(self, db: Database, bus: EventBus, clock: Clock) -> None:
        self.db = db
        self.bus = bus
        self.clock = clock

    def dispatch(self, events: list[dict[str, Any]]) -> str | None:
        if not events:
            return None
        ts = iso(self.clock.now())
        for ev in events:
            ev["alert_dispatched_at"] = ts
            clients = self.bus.publish("alert", ev)
            ev["alert_clients"] = clients
            self.db.execute(
                "UPDATE deal_events SET alert_dispatched_at = ?, alert_clients = ? WHERE id = ?",
                (ts, clients, ev["event_id"]),
            )
        return ts


class MultiNotifier(Notifier):
    """Local first (its timestamp is the scan's alert_dispatched_at), then the other channels.
    A failing secondary channel never affects local alerts or the scan."""

    name = "multi"

    def __init__(self, local: Notifier, *others: Notifier) -> None:
        self.local = local
        self.others = list(others)

    def dispatch(self, events: list[dict[str, Any]]) -> str | None:
        ts = self.local.dispatch(events)
        for n in self.others:
            try:
                n.dispatch(events)
            except Exception:  # noqa: BLE001
                logging.getLogger("mh.notify").exception("notifier failed", extra={"notifier": n.name})
        return ts

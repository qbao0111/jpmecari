from __future__ import annotations

import builtins
import json
import sqlite3

from app.clock import Clock, iso
from app.db import Database
from app.models.schemas import SearchQuery, Watch, WatchIn


def _row_to_watch(r: sqlite3.Row) -> Watch:
    return Watch(
        id=r["id"],
        name=r["name"],
        provider=r["provider"],
        search_url=r["search_url"],
        query=SearchQuery.model_validate_json(r["query_json"]),
        query_key=r["query_key"],
        include_keywords=json.loads(r["include_keywords"]),
        include_mode=r["include_mode"],
        exclude_keywords=json.loads(r["exclude_keywords"]),
        price_currency=r["price_currency"],
        min_price=r["min_price"],
        max_price=r["max_price"],
        conditions=json.loads(r["conditions"]),
        allow_unknown_condition=bool(r["allow_unknown_condition"]),
        available_only=bool(r["available_only"]),
        exclude_accessories=bool(r["exclude_accessories"]),
        telegram_enabled=bool(r["telegram_enabled"]),
        telegram_new=bool(r["telegram_new"]),
        telegram_price_drop=bool(r["telegram_price_drop"]),
        priority=r["priority"],
        notify=bool(r["notify"]),
        notify_price_drop=bool(r["notify_price_drop"]),
        requested_interval_s=r["requested_interval_s"],
        enabled=bool(r["enabled"]),
        baseline_done=bool(r["baseline_done"]),
        created_at=r["created_at"],
        updated_at=r["updated_at"],
    )


class WatchRepository:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def list(self, enabled_only: bool = False) -> builtins.list[Watch]:
        sql = "SELECT * FROM watches"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY priority DESC, id"
        return [_row_to_watch(r) for r in self.db.query(sql)]

    def get(self, watch_id: int) -> Watch | None:
        r = self.db.query_one("SELECT * FROM watches WHERE id = ?", (watch_id,))
        return _row_to_watch(r) if r else None

    def _values(self, w: WatchIn) -> tuple[object, ...]:
        return (
            w.name,
            w.provider,
            w.search_url,
            w.query.model_dump_json(),
            w.provider + ":" + w.query.key(),
            json.dumps(w.include_keywords, ensure_ascii=False),
            w.include_mode,
            json.dumps(w.exclude_keywords, ensure_ascii=False),
            w.price_currency,
            w.min_price,
            w.max_price,
            json.dumps(w.conditions),
            int(w.allow_unknown_condition),
            int(w.available_only),
            w.priority,
            int(w.notify),
            int(w.notify_price_drop),
            w.requested_interval_s,
            int(w.enabled),
            int(w.exclude_accessories),
            int(w.telegram_enabled),
            int(w.telegram_new),
            int(w.telegram_price_drop),
        )

    _COLS = (
        "name, provider, search_url, query_json, query_key, include_keywords, include_mode, "
        "exclude_keywords, price_currency, min_price, max_price, conditions, allow_unknown_condition, "
        "available_only, priority, notify, notify_price_drop, requested_interval_s, enabled, exclude_accessories, "
        "telegram_enabled, telegram_new, telegram_price_drop"
    )

    def create(self, w: WatchIn) -> Watch:
        now = iso(self.clock.now())
        with self.db.tx() as c:
            cur = c.execute(
                f"INSERT INTO watches ({self._COLS}, baseline_done, created_at, updated_at) "
                f"VALUES ({','.join('?' * 23)}, 0, ?, ?)",
                (*self._values(w), now, now),
            )
            wid = int(cur.lastrowid or 0)
        watch = self.get(wid)
        assert watch
        return watch

    def update(self, watch_id: int, w: WatchIn) -> Watch | None:
        old = self.get(watch_id)
        if not old:
            return None
        now = iso(self.clock.now())
        sets = ", ".join(f"{c.strip()} = ?" for c in self._COLS.split(","))
        new_key = w.provider + ":" + w.query.key()
        # A different query returns different results → re-baseline to avoid an alert flood.
        rebaseline = new_key != old.query_key
        with self.db.tx() as c:
            c.execute(
                f"UPDATE watches SET {sets}, updated_at = ?"
                + (", baseline_done = 0" if rebaseline else "")
                + " WHERE id = ?",
                (*self._values(w), now, watch_id),
            )
        return self.get(watch_id)

    def set_enabled(self, watch_id: int, enabled: bool) -> Watch | None:
        self.db.execute(
            "UPDATE watches SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), iso(self.clock.now()), watch_id),
        )
        return self.get(watch_id)

    def mark_baseline_done(self, watch_ids: builtins.list[int]) -> None:
        if not watch_ids:
            return
        q = ",".join("?" * len(watch_ids))
        self.db.execute(f"UPDATE watches SET baseline_done = 1 WHERE id IN ({q})", watch_ids)

    def delete(self, watch_id: int) -> bool:
        with self.db.tx() as c:
            cur = c.execute("DELETE FROM watches WHERE id = ?", (watch_id,))
        return cur.rowcount > 0

"""Idempotent ingestion: upsert listings, per-watch newness, matching, deal events.

Everything for one batch runs in a single SQLite transaction, so a crash mid-batch leaves no
half-applied state and replaying the same batch creates no duplicate events.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.clock import Clock, iso
from app.db import Database
from app.matching.engine import match, price_in
from app.models.schemas import Listing, Watch


@dataclass
class IngestResult:
    retrieved: int = 0
    unique: int = 0
    new_listings: int = 0
    duplicates: int = 0
    matched: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)  # alertable (new / price_drop)
    baseline_events: int = 0
    processing_ms: float = 0.0


class IngestService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def ingest(
        self,
        listings: list[Listing],
        watches: list[Watch],
        source_provider: str,
        scan_id: int | None,
        vnd_per_jpy: float | None = None,
    ) -> IngestResult:
        t0 = self.clock.perf()
        res = IngestResult(retrieved=len(listings))
        now = iso(self.clock.now())

        # De-duplicate within the batch (keep the first = newest occurrence).
        seen: set[tuple[str, str]] = set()
        batch: list[Listing] = []
        for li in listings:
            if li.key not in seen:
                seen.add(li.key)
                batch.append(li)
        res.unique = len(batch)

        baseline_ids = [w.id for w in watches if not w.baseline_done]
        created_ids: list[int] = []

        with self.db.tx() as c:
            for pos, li in enumerate(batch):
                old = c.execute(
                    "SELECT price_jpy, display_price, display_currency FROM listings "
                    "WHERE marketplace = ? AND listing_id = ?",
                    li.key,
                ).fetchone()
                is_new = old is None
                old_row = None if is_new else dict(old)
                if is_new:
                    res.new_listings += 1
                    c.execute(
                        "INSERT INTO listings (marketplace, listing_id, title, price_jpy, price_is_estimated, "
                        "display_price, display_currency, condition, status, thumbnail_url, url, "
                        "created_at_source, first_seen_at, last_seen_at, last_price_jpy, is_fixture, source_provider) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            li.marketplace, li.listing_id, li.title, li.price_jpy, int(li.price_is_estimated),
                            li.display_price, li.display_currency, li.condition, li.status, li.thumbnail_url,
                            li.url, li.created_at_source, now, now, li.price_jpy, int(li.is_fixture),
                            source_provider,
                        ),
                    )
                else:
                    res.duplicates += 1
                    # Keep existing values when the new observation lacks a field (never erase).
                    c.execute(
                        "UPDATE listings SET title = ?, "
                        "last_price_jpy = CASE WHEN ? IS NOT NULL AND price_jpy IS NOT ? THEN price_jpy ELSE last_price_jpy END, "
                        "price_jpy = COALESCE(?, price_jpy), price_is_estimated = ?, "
                        "display_price = COALESCE(?, display_price), display_currency = COALESCE(?, display_currency), "
                        "condition = COALESCE(?, condition), "
                        "status = CASE WHEN ? = 'unknown' THEN status ELSE ? END, "
                        "thumbnail_url = COALESCE(?, thumbnail_url), url = COALESCE(?, url), last_seen_at = ? "
                        "WHERE marketplace = ? AND listing_id = ?",
                        (
                            li.title, li.price_jpy, li.price_jpy, li.price_jpy, int(li.price_is_estimated),
                            li.display_price, li.display_currency, li.condition, li.status, li.status,
                            li.thumbnail_url, li.url, now, *li.key,
                        ),
                    )
                if scan_id is not None:
                    c.execute(
                        "INSERT OR IGNORE INTO scan_items (scan_id, position, marketplace, listing_id, price_jpy, is_new) "
                        "VALUES (?,?,?,?,?,?)",
                        (scan_id, pos, *li.key, li.price_jpy, int(is_new)),
                    )

                new_for: list[Watch] = []
                baseline_for: list[Watch] = []
                drop_for: list[Watch] = []
                any_match = False
                for w in watches:
                    m = match(li, w, vnd_per_jpy)
                    was_seen = (
                        c.execute(
                            "SELECT 1 FROM watch_seen WHERE watch_id = ? AND marketplace = ? AND listing_id = ?",
                            (w.id, *li.key),
                        ).fetchone()
                        is not None
                    )
                    if not was_seen:
                        c.execute(
                            "INSERT OR IGNORE INTO watch_seen (watch_id, marketplace, listing_id, seen_at) "
                            "VALUES (?,?,?,?)",
                            (w.id, *li.key, now),
                        )
                    if not m.matched:
                        continue
                    any_match = True
                    if not was_seen:
                        (baseline_for if not w.baseline_done else new_for).append(w)
                    elif w.notify_price_drop and old_row is not None and w.max_price is not None:
                        old_v = price_in(old_row, w.price_currency, vnd_per_jpy)
                        new_v = price_in(li, w.price_currency, vnd_per_jpy)
                        if old_v is not None and new_v is not None and new_v < old_v and old_v > w.max_price:
                            drop_for.append(w)  # crossed below the watch's max price
                if any_match:
                    res.matched += 1

                alert_new = [w for w in new_for if w.notify]
                if alert_new:
                    ev = self._event(c, li, "new", alert_new, now, scan_id, 0)
                    if ev:
                        created_ids.append(ev)
                if baseline_for and self._event(c, li, "baseline", baseline_for, now, scan_id, 0):
                    res.baseline_events += 1
                alert_drop = [w for w in drop_for if w.notify]
                drop_key = li.price_jpy if li.price_jpy is not None else li.display_price
                if alert_drop and drop_key is not None:
                    ev = self._event(c, li, "price_drop", alert_drop, now, scan_id, drop_key)
                    if ev:
                        created_ids.append(ev)

            if baseline_ids:
                q = ",".join("?" * len(baseline_ids))
                c.execute(f"UPDATE watches SET baseline_done = 1 WHERE id IN ({q})", baseline_ids)

        res.events = [e for e in (get_event(self.db, i) for i in created_ids) if e]
        res.processing_ms = (self.clock.perf() - t0) * 1000
        return res

    def _event(
        self, c: Any, li: Listing, kind: str, watches: list[Watch], now: str, scan_id: int | None, price_key: int
    ) -> int | None:
        ids = [w.id for w in watches]
        names = [w.name for w in watches]
        with_max = [w for w in watches if w.max_price is not None]
        cur_ = with_max[0].price_currency if with_max else None
        maxes = [w.max_price for w in with_max if w.price_currency == cur_ and w.max_price is not None]
        cur = c.execute(
            "INSERT OR IGNORE INTO deal_events (marketplace, listing_id, kind, price_key, price_jpy, watch_ids, "
            "watch_names, target_max_price, target_currency, created_at, scan_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                *li.key, kind, price_key, li.price_jpy, json.dumps(ids), json.dumps(names, ensure_ascii=False),
                max(maxes) if maxes else None, cur_, now, scan_id,
            ),
        )
        if cur.rowcount:
            return int(cur.lastrowid)
        # Event already exists (another watch, earlier): merge watch names, do not re-alert.
        row = c.execute(
            "SELECT id, watch_ids, watch_names FROM deal_events WHERE marketplace = ? AND listing_id = ? "
            "AND kind = ? AND price_key = ?",
            (*li.key, kind, price_key),
        ).fetchone()
        if row:
            old_ids = json.loads(row["watch_ids"])
            old_names = json.loads(row["watch_names"])
            for i, n in zip(ids, names, strict=True):
                if i not in old_ids:
                    old_ids.append(i)
                    old_names.append(n)
            c.execute(
                "UPDATE deal_events SET watch_ids = ?, watch_names = ? WHERE id = ?",
                (json.dumps(old_ids), json.dumps(old_names, ensure_ascii=False), row["id"]),
            )
        return None


EVENT_SELECT = (
    "SELECT e.id AS event_id, e.kind, e.price_jpy AS event_price, e.watch_ids, e.watch_names, e.target_max_price, e.target_currency, "
    "e.created_at AS event_created_at, e.alert_dispatched_at, e.alert_clients, e.reviewed_at, e.scan_id, l.* "
    "FROM deal_events e JOIN listings l ON l.marketplace = e.marketplace AND l.listing_id = e.listing_id"
)


def event_row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["watch_ids"] = json.loads(d["watch_ids"])
    d["watch_names"] = json.loads(d["watch_names"])
    d["is_fixture"] = bool(d["is_fixture"])
    d["price_is_estimated"] = bool(d["price_is_estimated"])
    return d


def get_event(db: Database, event_id: int) -> dict[str, Any] | None:
    r = db.query_one(EVENT_SELECT + " WHERE e.id = ?", (event_id,))
    return event_row(r) if r else None

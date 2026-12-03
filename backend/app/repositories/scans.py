from __future__ import annotations

import json
from typing import Any

from app.db import Database

SCAN_CSV_COLUMNS = [
    "id",
    "group_key",
    "provider",
    "trigger",
    "watch_ids",
    "scheduled_at",
    "started_at",
    "finished_at",
    "request_ms",
    "processing_ms",
    "http_status",
    "retrieved",
    "new_count",
    "matched",
    "new_deals",
    "duplicates",
    "alert_dispatched_at",
    "outcome",
    "error",
    "acquisition",
    "source_fresh",
    "snapshot_hash",
    "newest_created_at",
]


class ScanRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def start(
        self, group_key: str, provider: str, trigger: str, watch_ids: list[int], scheduled_at: str | None, started_at: str
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO scans (group_key, provider, trigger, watch_ids, scheduled_at, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (group_key, provider, trigger, json.dumps(watch_ids), scheduled_at, started_at),
        )
        return int(cur.lastrowid or 0)

    def finish(self, scan_id: int, **fields: Any) -> None:
        allowed = set(SCAN_CSV_COLUMNS) - {"id"}
        cols = [k for k in fields if k in allowed]
        if not cols:
            return
        self.db.execute(
            f"UPDATE scans SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
            (*[fields[c] for c in cols], scan_id),
        )

    def recent(self, limit: int = 200, group_key: str | None = None) -> list[dict[str, Any]]:
        if group_key:
            rows = self.db.query(
                "SELECT * FROM scans WHERE group_key = ? ORDER BY id DESC LIMIT ?", (group_key, limit)
            )
        else:
            rows = self.db.query("SELECT * FROM scans ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def items(self, scan_id: int) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT si.position, si.is_new, si.price_jpy AS observed_price, l.* FROM scan_items si "
            "LEFT JOIN listings l ON l.marketplace = si.marketplace AND l.listing_id = si.listing_id "
            "WHERE si.scan_id = ? ORDER BY si.position",
            (scan_id,),
        )
        return [dict(r) for r in rows]

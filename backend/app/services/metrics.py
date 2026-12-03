"""Measured performance metrics computed from persisted scan history."""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any

from app.clock import Clock, iso, parse_iso
from app.db import Database


def outbox_metrics(db: Database, since: str) -> dict[str, Any]:
    from app.notifications.telegram import outbox_metrics as _m

    return _m(db, since)


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank-with-interpolation percentile; None for empty input."""
    if not values:
        return None
    v = sorted(values)
    if len(v) == 1:
        return round(v[0], 2)
    k = (len(v) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 2)


def _stats(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "max": round(max(values), 2) if values else None,
    }


def memory_rss_mb() -> float | None:
    try:
        import psutil

        return round(psutil.Process(os.getpid()).memory_info().rss / 1_048_576, 1)
    except Exception:  # noqa: BLE001
        return None


def compute_metrics(db: Database, clock: Clock, hours: float = 24, group_key: str | None = None) -> dict[str, Any]:
    since = iso(clock.now() - timedelta(hours=hours))
    sql = "SELECT * FROM scans WHERE started_at >= ?"
    params: list[Any] = [since]
    if group_key:
        sql += " AND group_key = ?"
        params.append(group_key)
    rows = [dict(r) for r in db.query(sql + " ORDER BY started_at", params)]
    ok = [r for r in rows if r["outcome"] == "ok"]
    failed = [r for r in rows if r["outcome"] not in (None, "ok")]

    req = [r["request_ms"] for r in ok if r["request_ms"] is not None]
    proc = [r["processing_ms"] for r in ok if r["processing_ms"] is not None]

    # Scheduler delay: actual start - scheduled time (auto scans only).
    delay = [
        (parse_iso(r["started_at"]) - parse_iso(r["scheduled_at"])).total_seconds() * 1000
        for r in rows
        if r["scheduled_at"]
    ]

    # Effective interval: gap between consecutive starts in the same group (auto + companion).
    intervals: list[float] = []
    last: dict[str, datetime] = {}
    for r in rows:
        if r["trigger"] == "manual":
            continue
        t = parse_iso(r["started_at"])
        if r["group_key"] in last:
            intervals.append((t - last[r["group_key"]]).total_seconds())
        last[r["group_key"]] = t

    # Discovery → alert dispatch latency (ms) and dashboard-delivery count.
    ev_rows = db.query(
        "SELECT e.created_at, e.alert_dispatched_at, e.alert_clients, s.started_at "
        "FROM deal_events e LEFT JOIN scans s ON s.id = e.scan_id "
        "WHERE e.kind != 'baseline' AND e.created_at >= ?",
        (since,),
    )
    alert_lat = []
    scan_to_alert = []
    for er in ev_rows:
        if er["alert_dispatched_at"]:
            alert_lat.append(
                (parse_iso(er["alert_dispatched_at"]) - parse_iso(er["created_at"])).total_seconds() * 1000
            )
            if er["started_at"]:
                scan_to_alert.append(
                    (parse_iso(er["alert_dispatched_at"]) - parse_iso(er["started_at"])).total_seconds() * 1000
                )

    # Listing creation (as reported by the source) → first discovery, for genuinely new deals only.
    creation_lat: list[float] = []
    for cr in db.query(
        "SELECT l.created_at_source, l.first_seen_at FROM deal_events e JOIN listings l "
        "ON l.marketplace = e.marketplace AND l.listing_id = e.listing_id "
        "WHERE e.kind = 'new' AND l.created_at_source IS NOT NULL AND e.created_at >= ?",
        (since,),
    ):
        d = (parse_iso(cr["first_seen_at"]) - parse_iso(cr["created_at_source"])).total_seconds()
        if d >= 0:
            creation_lat.append(d)
    # Gap between consecutive FRESH snapshots per group (actual source acquisition frequency).
    fresh_gaps: list[float] = []
    last_fresh: dict[str, datetime] = {}
    for r in rows:
        if r["outcome"] == "ok" and r.get("source_fresh"):
            t = parse_iso(r["started_at"])
            if r["group_key"] in last_fresh:
                fresh_gaps.append((t - last_fresh[r["group_key"]]).total_seconds())
            last_fresh[r["group_key"]] = t

    last_hour = iso(clock.now() - timedelta(hours=1))
    return {
        "window_hours": hours,
        "scans_total": len(rows),
        "scans_ok": len(ok),
        "scans_failed": len(failed),
        "error_rate": round(len(failed) / len(rows), 4) if rows else None,
        "scans_last_hour": sum(1 for r in rows if r["started_at"] >= last_hour),
        "request_ms": _stats(req),
        "processing_ms": _stats(proc),
        "scheduler_delay_ms": _stats(delay),
        "effective_interval_s": _stats(intervals),
        "discovery_to_alert_ms": _stats(alert_lat),
        "scan_start_to_alert_ms": _stats(scan_to_alert),
        "alerts_sent": len(alert_lat),
        "alerts_without_dashboard": sum(1 for r in ev_rows if r["alert_dispatched_at"] and not r["alert_clients"]),
        "rate_limit_events": sum(1 for r in rows if r["outcome"] == "rate_limited"),
        "creation_to_discovery_s": _stats(creation_lat),
        "fresh_snapshot_interval_s": _stats(fresh_gaps),
        "marketplace_scans_ok": sum(1 for r in ok if r.get("source_fresh") and r.get("acquisition") in ("autonomous", "manual")),
        "autonomous_scans_ok": sum(1 for r in ok if r.get("source_fresh") and r.get("acquisition") == "autonomous"),
        "synthetic_scans_ok": sum(1 for r in ok if r.get("acquisition") == "synthetic"),
        "no_new_snapshot": sum(1 for r in rows if r["outcome"] == "no_new_snapshot"),
        "telegram": outbox_metrics(db, since),
        "memory_rss_mb": memory_rss_mb(),
    }


def apply_retention(db: Database, clock: Clock, days: int) -> dict[str, int]:
    cutoff = iso(clock.now() - timedelta(days=days))
    snap_cutoff = iso(clock.now() - timedelta(days=min(days, 7)))
    with db.tx() as c:
        a = c.execute(
            "DELETE FROM scan_items WHERE scan_id IN (SELECT id FROM scans WHERE started_at < ?)", (snap_cutoff,)
        ).rowcount
        b = c.execute("DELETE FROM scans WHERE started_at < ?", (cutoff,)).rowcount
        d = c.execute(
            "DELETE FROM listings WHERE last_seen_at < ? AND NOT EXISTS (SELECT 1 FROM deal_events e "
            "WHERE e.marketplace = listings.marketplace AND e.listing_id = listings.listing_id "
            "AND e.kind != 'baseline')",
            (cutoff,),
        ).rowcount
        c.execute(
            "DELETE FROM watch_seen WHERE NOT EXISTS (SELECT 1 FROM listings l "
            "WHERE l.marketplace = watch_seen.marketplace AND l.listing_id = watch_seen.listing_id)"
        )
        c.execute(
            "DELETE FROM deal_events WHERE kind = 'baseline' AND NOT EXISTS (SELECT 1 FROM listings l "
            "WHERE l.marketplace = deal_events.marketplace AND l.listing_id = deal_events.listing_id)"
        )
        c.execute("DELETE FROM telegram_outbox WHERE created_at < ?", (cutoff,))
    return {"scan_items": a, "scans": b, "listings": d}

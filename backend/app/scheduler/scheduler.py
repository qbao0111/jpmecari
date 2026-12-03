"""Central asyncio scheduler.

- Watches with an identical provider query share one group (coalescing): one fetch, results
  matched against every watch in the group.
- Effective interval = max(requested, provider minimum, global request budget share).
- One request at a time per provider (semaphore); a group never overlaps itself.
- Missed time is never "caught up": the next run is scheduled from the actual start time.
- RateLimited honors Retry-After; transient errors back off exponentially; AccessBlocked
  pauses the provider until the user resumes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.clock import Clock, iso, parse_iso
from app.db import Database
from app.events import EventBus
from app.models.schemas import Listing, SearchQuery, Watch
from app.notifications.base import Notifier
from app.providers.base import (
    AccessBlocked,
    Provider,
    ProviderError,
    ProviderMode,
    ProviderTimeout,
    RateLimited,
)
from app.repositories.scans import ScanRepository
from app.repositories.settings import SettingsRepository
from app.repositories.watches import WatchRepository
from app.services.pipeline import IngestResult, IngestService

log = logging.getLogger("mh.scheduler")

MAX_BACKOFF_S = 900


@dataclass
class GroupState:
    key: str
    provider: str
    query: SearchQuery
    watch_ids: list[int]
    requested_interval_s: int
    next_due: datetime | None = None
    in_flight: bool = False
    consecutive_failures: int = 0
    backoff_until: datetime | None = None
    last_started: datetime | None = None
    last_finished: datetime | None = None
    last_success: datetime | None = None
    last_error: str | None = None
    last_scan_id: int | None = None
    budget_deferred: int = 0


class TokenBucket:
    """Global request budget: `per_hour` requests, burst capacity of 2."""

    def __init__(self, per_hour: int, clock: Clock, capacity: float = 2.0) -> None:
        self.clock = clock
        self.per_hour = per_hour
        self.capacity = capacity
        self.tokens = capacity
        self.last = clock.now()

    def _refill(self) -> None:
        now = self.clock.now()
        elapsed = (now - self.last).total_seconds()
        self.last = now
        self.tokens = min(self.capacity, self.tokens + elapsed * self.per_hour / 3600)

    def try_acquire(self) -> bool:
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


@dataclass
class ScanOutcome:
    scan_id: int
    outcome: str
    result: IngestResult | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Scheduler:
    def __init__(
        self,
        db: Database,
        providers: dict[str, Provider],
        watches: WatchRepository,
        settings: SettingsRepository,
        scans: ScanRepository,
        ingest: IngestService,
        notifier: Notifier,
        bus: EventBus,
        clock: Clock,
        tick_s: float = 0.5,
    ) -> None:
        self.db = db
        self.providers = providers
        self.watches = watches
        self.settings = settings
        self.scans = scans
        self.ingest = ingest
        self.notifier = notifier
        self.bus = bus
        self.clock = clock
        self.tick_s = tick_s
        self.groups: dict[str, GroupState] = {}
        self._sems = {name: asyncio.Semaphore(1) for name in providers}
        self._tasks: set[asyncio.Task[Any]] = set()
        self._loop_task: asyncio.Task[None] | None = None
        self._stopping = False
        s = settings.get()
        self.bucket = TokenBucket(s.request_budget_per_hour, clock)
        self.monitoring = s.monitoring_enabled
        self.paused_providers: dict[str, str] = {
            r["provider"]: r["reason"] or "" for r in db.query("SELECT * FROM provider_state WHERE paused = 1")
        }
        self.started_at = clock.now()

    # ---------- configuration ----------
    def sync_groups(self) -> None:
        watches = self.watches.list(enabled_only=True)
        fresh: dict[str, list[Watch]] = {}
        for w in watches:
            p = self.providers.get(w.provider)
            if not p or not p.capabilities().supports_polling:
                continue
            fresh.setdefault(w.query_key, []).append(w)
        for key in list(self.groups):
            if key not in fresh and not self.groups[key].in_flight:
                del self.groups[key]
        for key, ws in fresh.items():
            requested = min(w.requested_interval_s for w in ws)
            g = self.groups.get(key)
            if g is None:
                self.groups[key] = GroupState(
                    key=key, provider=ws[0].provider, query=ws[0].query,
                    watch_ids=[w.id for w in ws], requested_interval_s=requested,
                )
            else:
                g.watch_ids = [w.id for w in ws]
                if requested != g.requested_interval_s:
                    g.requested_interval_s = requested
                    # Interval changed: reschedule from the last actual start (never earlier than now).
                    if g.last_started and not g.in_flight and g.next_due:
                        new_due = g.last_started + timedelta(seconds=self.effective_interval(g))
                        g.next_due = max(new_due, self.clock.now())
        s = self.settings.get()
        self.bucket.per_hour = s.request_budget_per_hour

    def effective_interval(self, g: GroupState) -> int:
        caps = self.providers[g.provider].capabilities()
        n_polling = max(1, sum(1 for x in self.groups.values() if self._pollable(x)))
        budget = self.settings.get().request_budget_per_hour
        budget_share = math.ceil(3600 * n_polling / budget)
        values = [g.requested_interval_s, caps.min_interval_s, budget_share]
        if caps.max_requests_per_hour:
            n_prov = max(1, sum(1 for x in self.groups.values() if x.provider == g.provider))
            values.append(math.ceil(3600 * n_prov / caps.max_requests_per_hour))
        return max(values)

    def _pollable(self, g: GroupState) -> bool:
        caps = self.providers[g.provider].capabilities()
        return caps.mode != ProviderMode.BLOCKED and g.provider not in self.paused_providers

    # ---------- lifecycle ----------
    async def start(self) -> None:
        self._stopping = False
        self.sync_groups()
        self._loop_task = asyncio.create_task(self._loop(), name="scheduler-loop")

    async def stop(self, timeout: float = 10.0) -> None:
        self._stopping = True
        if self._loop_task:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
        if self._tasks:
            _, pending = await asyncio.wait(self._tasks, timeout=timeout)
            for t in pending:
                t.cancel()

    async def _loop(self) -> None:
        while not self._stopping:
            try:
                await self.tick()
            except Exception:  # never let the loop die
                log.exception("scheduler tick failed")
            await self.clock.sleep(self._sleep_for())

    def _sleep_for(self) -> float:
        """Sleep until the earliest due group (clamped), so scans start close to schedule."""
        now = self.clock.now()
        dues = [
            (g.next_due - now).total_seconds()
            for g in self.groups.values()
            if g.next_due and not g.in_flight and self.monitoring
        ]
        if not dues:
            return self.tick_s
        return min(self.tick_s, max(0.02, min(dues)))

    async def wait_idle(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def set_monitoring(self, enabled: bool) -> None:
        self.monitoring = enabled
        self.settings.update(monitoring_enabled=enabled)
        self.bus.publish("status", self.status())

    def resume_provider(self, name: str) -> None:
        self.paused_providers.pop(name, None)
        self.db.execute(
            "INSERT INTO provider_state(provider, paused, reason, updated_at) VALUES (?, 0, NULL, ?) "
            "ON CONFLICT(provider) DO UPDATE SET paused = 0, reason = NULL, updated_at = excluded.updated_at",
            (name, iso(self.clock.now())),
        )
        for g in self.groups.values():
            if g.provider == name:
                g.backoff_until = None
                g.consecutive_failures = 0
        self.bus.publish("status", self.status())

    def _pause_provider(self, name: str, reason: str) -> None:
        self.paused_providers[name] = reason
        self.db.execute(
            "INSERT INTO provider_state(provider, paused, reason, updated_at) VALUES (?, 1, ?, ?) "
            "ON CONFLICT(provider) DO UPDATE SET paused = 1, reason = excluded.reason, updated_at = excluded.updated_at",
            (name, reason, iso(self.clock.now())),
        )
        log.warning("provider paused", extra={"provider": name, "reason": reason})

    # ---------- scheduling ----------
    async def tick(self) -> list[str]:
        """Launch due groups. Returns keys launched (for tests)."""
        self.sync_groups()
        if not self.monitoring:
            return []
        now = self.clock.now()
        launched: list[str] = []
        for g in sorted(self.groups.values(), key=lambda x: x.next_due or now):
            if g.in_flight or not self._pollable(g):
                continue
            if g.backoff_until and now < g.backoff_until:
                continue
            if g.next_due is None:
                g.next_due = now
            if now < g.next_due:
                continue
            if not self.bucket.try_acquire():
                g.budget_deferred += 1
                continue
            self._launch(g, "auto", g.next_due)
            launched.append(g.key)
        return launched

    def scan_now(self, group_key: str | None = None) -> list[dict[str, Any]]:
        """Manual scan, still subject to the budget, provider minimum gap and pauses."""
        self.sync_groups()
        now = self.clock.now()
        out = []
        targets = [self.groups[group_key]] if group_key in self.groups else list(self.groups.values())
        if group_key and group_key not in self.groups:
            return [{"group": group_key, "started": False, "reason": "not_found"}]
        for g in targets:
            caps = self.providers[g.provider].capabilities()
            reason = None
            if caps.mode == ProviderMode.BLOCKED:
                reason = "provider_blocked"
            elif g.provider in self.paused_providers:
                reason = "provider_paused"
            elif g.in_flight:
                reason = "in_flight"
            elif g.backoff_until and now < g.backoff_until:
                reason = "backoff"
            elif g.last_started and (now - g.last_started).total_seconds() < caps.min_interval_s:
                reason = "min_interval"
            elif not self.bucket.try_acquire():
                reason = "budget"
            if reason is None:
                self._launch(g, "manual", None)
            out.append({"group": g.key, "started": reason is None, "reason": reason})
        return out

    def _launch(self, g: GroupState, trigger: str, scheduled: datetime | None) -> None:
        g.in_flight = True
        task = asyncio.create_task(self._run(g, trigger, scheduled), name=f"scan-{g.key}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, g: GroupState, trigger: str, scheduled: datetime | None) -> ScanOutcome:
        provider = self.providers[g.provider]
        s = self.settings.get()
        try:
            async with self._sems[g.provider]:
                started = self.clock.now()
                g.last_started = started
                scan_id = self.scans.start(
                    g.key, g.provider, trigger, g.watch_ids, iso(scheduled) if scheduled else None, iso(started)
                )
                g.last_scan_id = scan_id
                t0 = self.clock.perf()
                try:
                    try:
                        fr = await asyncio.wait_for(provider.fetch(g.query), timeout=s.request_timeout_s)
                    except TimeoutError as e:
                        raise ProviderTimeout(f"timeout after {s.request_timeout_s}s") from e
                    request_ms = (self.clock.perf() - t0) * 1000 or fr.request_ms
                    watches = [w for w in (self.watches.get(i) for i in g.watch_ids) if w and w.enabled]
                    outcome = self._finish_success(scan_id, g.provider, fr.listings, watches, request_ms, fr.http_status)
                    g.consecutive_failures = 0
                    g.backoff_until = None
                    g.last_error = None
                    g.last_success = self.clock.now()
                    interval = self.effective_interval(g)
                    finished = self.clock.now()
                    g.next_due = max(started + timedelta(seconds=interval), finished + timedelta(seconds=1))
                    return outcome
                except Exception as e:  # noqa: BLE001 — provider failures must not crash the app
                    return self._finish_error(g, scan_id, e, (self.clock.perf() - t0) * 1000, started)
        finally:
            g.in_flight = False
            g.last_finished = self.clock.now()
            self.bus.publish("status", self.status())

    def _finish_success(
        self,
        scan_id: int,
        provider: str,
        listings: list[Listing],
        watches: list[Watch],
        request_ms: float | None,
        http_status: int | None,
        snapshot: str | None = None,
    ) -> ScanOutcome:
        acquisition = self.providers[provider].capabilities().acquisition
        newest = max((li.created_at_source for li in listings if li.created_at_source), default=None)
        res = self.ingest.ingest(listings, watches, provider, scan_id, self.settings.get().vnd_per_jpy)
        dispatched = self.notifier.dispatch(res.events)
        self.scans.finish(
            scan_id,
            finished_at=iso(self.clock.now()),
            request_ms=round(request_ms, 2) if request_ms is not None else None,
            processing_ms=round(res.processing_ms, 2),
            http_status=http_status,
            retrieved=res.retrieved,
            new_count=res.new_listings,
            matched=res.matched,
            new_deals=len(res.events),
            duplicates=res.duplicates,
            alert_dispatched_at=dispatched,
            outcome="ok",
            acquisition=acquisition,
            source_fresh=1,
            snapshot_hash=snapshot or snapshot_hash(listings),
            newest_created_at=newest,
        )
        row = self.scans.recent(1)[0] if scan_id else None
        self.bus.publish("scan", row)
        if res.new_listings:
            self.bus.publish("listings", {"scan_id": scan_id, "new": res.new_listings})
        return ScanOutcome(scan_id=scan_id, outcome="ok", result=res)

    def _finish_error(
        self, g: GroupState, scan_id: int, e: Exception, request_ms: float, started: datetime
    ) -> ScanOutcome:
        now = self.clock.now()
        interval = self.effective_interval(g)
        status = getattr(e, "http_status", None)
        if isinstance(e, RateLimited):
            delay = e.retry_after_s if e.retry_after_s is not None else interval * 2
            outcome = "rate_limited"
            g.consecutive_failures += 1
            g.backoff_until = now + timedelta(seconds=min(max(delay, interval), MAX_BACKOFF_S * 4))
        elif isinstance(e, AccessBlocked):
            outcome = "blocked"
            g.consecutive_failures += 1
            self._pause_provider(g.provider, str(e))
        else:
            outcome = "timeout" if isinstance(e, ProviderTimeout) else "error"
            if not isinstance(e, ProviderError):
                log.exception("unexpected provider error", exc_info=e)
            g.consecutive_failures += 1
            delay = min(max(interval, 10) * 2 ** (g.consecutive_failures - 1), MAX_BACKOFF_S)
            g.backoff_until = now + timedelta(seconds=delay)
        g.last_error = f"{type(e).__name__}: {e}"[:500]
        g.next_due = max(started + timedelta(seconds=interval), g.backoff_until or now)
        self.scans.finish(
            scan_id,
            finished_at=iso(now),
            request_ms=round(request_ms, 2),
            http_status=status,
            outcome=outcome,
            error=g.last_error,
            acquisition=self.providers[g.provider].capabilities().acquisition,
            source_fresh=0,
        )
        log.warning("scan failed", extra={"group": g.key, "outcome": outcome, "error": g.last_error})
        self.bus.publish("scan", self.scans.recent(1)[0])
        return ScanOutcome(scan_id=scan_id, outcome=outcome, error=g.last_error)

    # ---------- externally pushed batches (companion) ----------
    def ingest_external(self, provider: str, query: SearchQuery, listings: list[Listing]) -> dict[str, Any]:
        query_key = provider + ":" + query.key()
        watches = [w for w in self.watches.list(enabled_only=True) if w.query_key == query_key]
        now = self.clock.now()
        scan_id = self.scans.start(query_key, provider, "companion", [w.id for w in watches], None, iso(now))
        snap = snapshot_hash(listings)
        prev = self.db.query_one(
            "SELECT snapshot_hash FROM scans WHERE group_key = ? AND id < ? AND source_fresh = 1 ORDER BY id DESC LIMIT 1",
            (query_key, scan_id),
        )
        if prev and prev["snapshot_hash"] == snap:
            # Same result page as last time (e.g. the tab re-rendered): processing happened,
            # but no new source data was acquired → not a marketplace scan.
            self.scans.finish(
                scan_id, finished_at=iso(self.clock.now()), retrieved=len(listings), outcome="no_new_snapshot",
                acquisition="manual", source_fresh=0, snapshot_hash=snap,
            )
            self.bus.publish("scan", self.scans.recent(1)[0])
            return {"scan_id": scan_id, "watches": [w.name for w in watches], "retrieved": len(listings), "new": 0,
                    "matched": 0, "new_deals": 0, "processing_ms": 0.0, "fresh": False}
        outcome = self._finish_success(scan_id, provider, listings, watches, None, None, snap)
        res = outcome.result
        assert res
        return {
            "scan_id": scan_id,
            "watches": [w.name for w in watches],
            "retrieved": res.retrieved,
            "new": res.new_listings,
            "matched": res.matched,
            "new_deals": len(res.events),
            "processing_ms": round(res.processing_ms, 2),
            "fresh": True,
        }

    # ---------- status ----------
    def status(self) -> dict[str, Any]:
        now = self.clock.now()
        groups: list[dict[str, Any]] = []
        for g in self.groups.values():
            caps = self.providers[g.provider].capabilities()
            state = "idle"
            if caps.mode == ProviderMode.BLOCKED:
                state = "blocked"
            elif g.provider in self.paused_providers:
                state = "paused_provider"
            elif g.in_flight:
                state = "scanning"
            elif g.backoff_until and now < g.backoff_until:
                state = "backoff"
            elif not self.monitoring:
                state = "stopped"
            groups.append(
                {
                    "key": g.key,
                    "provider": g.provider,
                    "provider_mode": caps.mode.value,
                    "watch_ids": g.watch_ids,
                    "requested_interval_s": g.requested_interval_s,
                    "effective_interval_s": self.effective_interval(g),
                    "next_due": iso(g.next_due) if g.next_due and self.monitoring and self._pollable(g) else None,
                    "state": state,
                    "consecutive_failures": g.consecutive_failures,
                    "backoff_until": iso(g.backoff_until) if g.backoff_until else None,
                    "last_started": iso(g.last_started) if g.last_started else None,
                    "last_success": iso(g.last_success) if g.last_success else None,
                    "last_error": g.last_error,
                    "budget_deferred": g.budget_deferred,
                    "blocked_reason": caps.description if caps.mode == ProviderMode.BLOCKED else None,
                }
            )
        modes = sorted({w.provider for w in self.watches.list(enabled_only=True)})
        data_modes = sorted({self.providers[m].capabilities().mode.value for m in modes if m in self.providers})
        if not self.monitoring:
            overall = "paused"
        elif self.paused_providers or any(g["state"] == "blocked" for g in groups):
            overall = "blocked" if all(g["state"] in ("blocked", "paused_provider") for g in groups) else "degraded"
        elif any(g["consecutive_failures"] >= 3 for g in groups):
            overall = "degraded"
        else:
            overall = "running"
        return {
            "monitoring": self.monitoring,
            "overall": overall,
            "acquisition": self.acquisition_status(),
            "data_modes": data_modes,
            "paused_providers": self.paused_providers,
            "groups": groups,
            "now": iso(now),
        }

    def acquisition_status(self) -> dict[str, Any]:
        """Is anything acquiring fresh marketplace data WITHOUT a human? (the key business question)"""
        now = self.clock.now()
        providers: list[dict[str, Any]] = []
        used = sorted({w.provider for w in self.watches.list(enabled_only=True)})
        for name in used:
            p = self.providers.get(name)
            if not p:
                continue
            caps = p.capabilities()
            row = self.db.query_one(
                "SELECT MAX(started_at) t FROM scans WHERE provider = ? AND source_fresh = 1", (name,)
            )
            last_fresh = row["t"] if row else None
            intervals = [self.effective_interval(g) for g in self.groups.values() if g.provider == name]
            expected = min(intervals) if intervals else None
            age = (now - parse_iso(last_fresh)).total_seconds() if last_fresh else None
            stale_after = max(self.settings.get().stale_after_s, 3 * expected) if expected else self.settings.get().stale_after_s
            receiving = (
                self.monitoring
                and caps.mode not in (ProviderMode.BLOCKED,)
                and name not in self.paused_providers
                and age is not None
                and age <= stale_after
            )
            providers.append(
                {
                    "provider": name,
                    "label": caps.label,
                    "mode": caps.mode.value,
                    "acquisition": caps.acquisition,
                    "requires_human_interaction": caps.requires_human_interaction,
                    "last_fresh_snapshot_at": last_fresh,
                    "age_s": round(age) if age is not None else None,
                    "expected_interval_s": expected,
                    "receiving_fresh_data": receiving,
                }
            )
        autonomous = [
            p for p in providers if p["acquisition"] == "autonomous" and p["mode"] == ProviderMode.LIVE.value
        ]
        return {
            "providers": providers,
            "autonomous_configured": bool(autonomous),
            "autonomous_receiving": any(p["receiving_fresh_data"] for p in autonomous),
            "requires_human_interaction": any(p["requires_human_interaction"] for p in providers),
            "synthetic_only": bool(providers) and all(p["acquisition"] == "synthetic" for p in providers),
        }


def snapshot_hash(listings: list[Listing]) -> str:
    raw = "|".join(f"{li.marketplace}:{li.listing_id}:{li.price_jpy}:{li.display_price}" for li in listings)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]

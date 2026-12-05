"""REST + SSE API used by the dashboard and the browser companion."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import secrets
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app.clock import iso
from app.logging_setup import ring
from app.main import Context
from app.matching.engine import match
from app.matching.presets import CAMERA_PRESETS
from app.matching.search_url import SearchUrlError, build_search_url, parse_search_url
from app.models.schemas import CONDITION_CODES, CONDITION_LABELS_JA, Listing, WatchIn
from app.providers.companion import CompanionBatch, normalize_card
from app.repositories.scans import SCAN_CSV_COLUMNS
from app.repositories.settings import EDITABLE
from app.services.metrics import compute_metrics
from app.services.pipeline import EVENT_SELECT, event_row

router = APIRouter(prefix="/api")
USERSCRIPT = Path(__file__).resolve().parent.parent / "static" / "companion.user.js"


def ctx(request: Request) -> Context:
    return request.app.state.ctx  # type: ignore[no-any-return]


def _watch_dict(c: Context, w: Any) -> dict[str, Any]:
    d = w.model_dump()
    d["original_search_url"] = build_search_url(w.query)
    caps = c.providers[w.provider].capabilities() if w.provider in c.providers else None
    d["provider_mode"] = caps.mode.value if caps else "unknown"
    last = c.db.query_one(
        "SELECT e.created_at, l.title FROM deal_events e JOIN listings l ON l.marketplace = e.marketplace "
        "AND l.listing_id = e.listing_id WHERE e.kind != 'baseline' AND EXISTS "
        "(SELECT 1 FROM json_each(e.watch_ids) j WHERE j.value = ?) ORDER BY e.id DESC LIMIT 1",
        (w.id,),
    )
    d["latest_match"] = dict(last) if last else None
    g = c.scheduler.groups.get(w.query_key)
    d["next_scan"] = iso(g.next_due) if g and g.next_due and c.scheduler.monitoring else None
    d["effective_interval_s"] = c.scheduler.effective_interval(g) if g else None
    return d


def _validate_provider(c: Context, w: WatchIn) -> None:
    if w.provider not in c.providers:
        raise HTTPException(422, f"unknown provider {w.provider}")
    if w.search_url:
        try:
            parse_search_url(w.search_url)
        except SearchUrlError as e:
            raise HTTPException(422, str(e)) from e


# ---------------- status / health ----------------
@router.get("/status")
async def status(request: Request) -> dict[str, Any]:
    c = ctx(request)
    s = c.scheduler.status()
    today = iso(c.clock.now().replace(hour=0, minute=0, second=0, microsecond=0))
    q1 = c.db.query_one
    s["counts"] = {
        "active_watches": q1("SELECT COUNT(*) n FROM watches WHERE enabled = 1")["n"],  # type: ignore[index]
        "watches": q1("SELECT COUNT(*) n FROM watches")["n"],  # type: ignore[index]
        "listings": q1("SELECT COUNT(*) n FROM listings")["n"],  # type: ignore[index]
        "matches_today": q1(
            "SELECT COUNT(*) n FROM deal_events WHERE kind != 'baseline' AND created_at >= ?", (today,)
        )["n"],  # type: ignore[index]
        "alerts_today": q1(
            "SELECT COUNT(*) n FROM deal_events WHERE alert_dispatched_at IS NOT NULL AND created_at >= ?", (today,)
        )["n"],  # type: ignore[index]
        "unread": q1("SELECT COUNT(*) n FROM deal_events WHERE kind != 'baseline' AND reviewed_at IS NULL")["n"],  # type: ignore[index]
        "scans_total": q1("SELECT COUNT(*) n FROM scans")["n"],  # type: ignore[index]
    }
    last_ok = q1("SELECT * FROM scans WHERE outcome = 'ok' AND source_fresh = 1 ORDER BY id DESC LIMIT 1")
    last_market = q1(
        "SELECT * FROM scans WHERE outcome = 'ok' AND source_fresh = 1 AND acquisition IN ('autonomous', 'manual') "
        "ORDER BY id DESC LIMIT 1"
    )
    s["last_marketplace_scan"] = dict(last_market) if last_market else None
    last_any = q1("SELECT * FROM scans ORDER BY id DESC LIMIT 1")
    s["last_successful_scan"] = dict(last_ok) if last_ok else None
    s["last_scan"] = dict(last_any) if last_any else None
    comp = q1("SELECT started_at FROM scans WHERE provider = 'companion' ORDER BY id DESC LIMIT 1")
    s["companion_last_batch"] = comp["started_at"] if comp else None
    st = c.settings.get()
    stale = []
    for g in s["groups"]:
        if g["last_success"] and s["monitoring"]:
            age = (c.clock.now() - _p(g["last_success"])).total_seconds()
            if age > max(st.stale_after_s, 3 * g["effective_interval_s"]):
                stale.append({"group": g["key"], "age_s": round(age)})
    has_companion = c.db.query_one("SELECT 1 FROM watches WHERE enabled = 1 AND provider = 'companion'")
    if has_companion and s["monitoring"]:
        age = (c.clock.now() - _p(comp["started_at"])).total_seconds() if comp else None
        if age is None or age > st.stale_after_s:
            stale.append({"group": "companion", "age_s": round(age) if age is not None else None})
    s["stale"] = stale
    first_scan = q1("SELECT MIN(started_at) t FROM scans")
    s["recent_errors"] = [
        dict(r)
        for r in c.db.query(
            "SELECT id, group_key, provider, started_at, outcome, error, http_status FROM scans "
            "WHERE outcome NOT IN ('ok') ORDER BY id DESC LIMIT 10"
        )
    ]
    s["first_scan_at"] = first_scan["t"] if first_scan else None
    s["dashboard_clients"] = c.bus.subscriber_count
    s["bind"] = {"host": c.config.host, "port": c.config.port, "loopback": c.config.is_loopback}
    return s


def _p(s: str) -> Any:
    from app.clock import parse_iso

    return parse_iso(s)


@router.get("/providers")
async def providers(request: Request) -> list[dict[str, Any]]:
    c = ctx(request)
    out = []
    for name, p in c.providers.items():
        h = await p.health()
        d = p.capabilities().to_dict()
        d["health"] = {"ok": h.ok, "status": h.status, "detail": h.detail}
        d["paused"] = c.scheduler.paused_providers.get(name)
        out.append(d)
    return out


@router.post("/providers/{name}/resume")
async def resume_provider(name: str, request: Request) -> dict[str, Any]:
    c = ctx(request)
    if name not in c.providers:
        raise HTTPException(404)
    c.scheduler.resume_provider(name)
    return c.scheduler.status()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "app": "mercari-hunter"}


# ---------------- monitoring control ----------------
@router.post("/monitor/start")
async def monitor_start(request: Request) -> dict[str, Any]:
    c = ctx(request)
    c.scheduler.set_monitoring(True)
    return c.scheduler.status()


@router.post("/monitor/stop")
async def monitor_stop(request: Request) -> dict[str, Any]:
    c = ctx(request)
    c.scheduler.set_monitoring(False)
    c.telegram.wake()  # drop queued deal notifications instead of sending them stale later
    return c.scheduler.status()


class ScanNowIn(BaseModel):
    group_key: str | None = None
    watch_id: int | None = None


@router.post("/scan-now")
async def scan_now(body: ScanNowIn, request: Request) -> dict[str, Any]:
    c = ctx(request)
    key = body.group_key
    if body.watch_id is not None:
        w = c.watches.get(body.watch_id)
        if not w:
            raise HTTPException(404)
        key = w.query_key
    return {"results": c.scheduler.scan_now(key)}


# ---------------- watches ----------------
@router.get("/watches")
async def list_watches(request: Request) -> list[dict[str, Any]]:
    c = ctx(request)
    return [_watch_dict(c, w) for w in c.watches.list()]


@router.post("/watches", status_code=201)
async def create_watch(body: WatchIn, request: Request) -> dict[str, Any]:
    c = ctx(request)
    _validate_provider(c, body)
    w = c.watches.create(body)
    c.scheduler.sync_groups()
    c.bus.publish("watches", {"id": w.id})
    return _watch_dict(c, w)


@router.get("/watches/{watch_id}")
async def get_watch(watch_id: int, request: Request) -> dict[str, Any]:
    c = ctx(request)
    w = c.watches.get(watch_id)
    if not w:
        raise HTTPException(404)
    return _watch_dict(c, w)


@router.put("/watches/{watch_id}")
async def update_watch(watch_id: int, body: WatchIn, request: Request) -> dict[str, Any]:
    c = ctx(request)
    _validate_provider(c, body)
    w = c.watches.update(watch_id, body)
    if not w:
        raise HTTPException(404)
    c.scheduler.sync_groups()
    c.bus.publish("watches", {"id": w.id})
    return _watch_dict(c, w)


@router.delete("/watches/{watch_id}", status_code=204, response_class=Response)
async def delete_watch(watch_id: int, request: Request) -> Response:
    c = ctx(request)
    if not c.watches.delete(watch_id):
        raise HTTPException(404)
    c.scheduler.sync_groups()
    c.bus.publish("watches", {"id": watch_id})
    return Response(status_code=204)


@router.post("/watches/{watch_id}/pause")
async def pause_watch(watch_id: int, request: Request) -> dict[str, Any]:
    return _set_enabled(request, watch_id, False)


@router.post("/watches/{watch_id}/resume")
async def resume_watch(watch_id: int, request: Request) -> dict[str, Any]:
    return _set_enabled(request, watch_id, True)


def _set_enabled(request: Request, watch_id: int, enabled: bool) -> dict[str, Any]:
    c = ctx(request)
    w = c.watches.set_enabled(watch_id, enabled)
    if not w:
        raise HTTPException(404)
    c.scheduler.sync_groups()
    c.bus.publish("watches", {"id": w.id})
    return _watch_dict(c, w)


@router.post("/watches/{watch_id}/duplicate", status_code=201)
async def duplicate_watch(watch_id: int, request: Request) -> dict[str, Any]:
    c = ctx(request)
    w = c.watches.get(watch_id)
    if not w:
        raise HTTPException(404)
    data = WatchIn(**w.model_dump(include=set(WatchIn.model_fields)))
    data.name = (w.name + " (bản sao)")[:80]
    data.enabled = False
    nw = c.watches.create(data)
    c.scheduler.sync_groups()
    return _watch_dict(c, nw)


class ParseUrlIn(BaseModel):
    url: str = Field(max_length=4096)


@router.post("/watches/parse-url")
async def parse_url(body: ParseUrlIn) -> dict[str, Any]:
    try:
        p = parse_search_url(body.url)
    except SearchUrlError as e:
        raise HTTPException(422, str(e)) from e
    q = p.query
    conditions = [CONDITION_CODES[i] for i in q.condition_ids]
    return {
        "query": q.model_dump(),
        "recognized": p.recognized,
        "ignored": p.ignored,
        "unsupported": p.unsupported,
        "canonical_url": build_search_url(q),
        "suggested": {
            "name": (q.keyword or "Mercari search")[:80],
            "min_price": q.price_min,
            "max_price": q.price_max,
            "conditions": conditions,
            "available_only": q.status == "on_sale",
        },
    }


@router.post("/watches/preview")
async def preview_rules(body: WatchIn, request: Request, limit: int = Query(200, le=1000)) -> dict[str, Any]:
    """Run the watch's local rules against listings already stored (no network)."""
    c = ctx(request)
    rows = c.db.query("SELECT * FROM listings ORDER BY first_seen_at DESC LIMIT ?", (limit,))
    rate = c.settings.get().vnd_per_jpy
    matched: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for r in rows:
        li = Listing(
            marketplace=r["marketplace"], listing_id=r["listing_id"], title=r["title"], price_jpy=r["price_jpy"],
            display_price=r["display_price"], display_currency=r["display_currency"],
            condition=r["condition"], status=r["status"],
        )
        m = match(li, body, rate)
        if m.matched:
            matched.append(dict(r))
        else:
            for reason in m.reasons:
                k = reason.split(":")[0]
                rejected[k] = rejected.get(k, 0) + 1
    return {"evaluated": len(rows), "matched": matched[:100], "matched_count": len(matched), "rejected": rejected}


@router.get("/presets")
async def presets() -> dict[str, Any]:
    return {"camera": CAMERA_PRESETS, "conditions": CONDITION_LABELS_JA}


# ---------------- listings & deals ----------------
@router.get("/listings")
async def listings(
    request: Request,
    feed: Literal["all", "deals"] = "deals",
    sort: Literal["discovered", "price", "discount"] = "discovered",
    limit: int = Query(100, ge=1, le=500),
    include_baseline: bool = False,
    unread_only: bool = False,
) -> list[dict[str, Any]]:
    c = ctx(request)
    if feed == "all":
        order = {"discovered": "l.first_seen_at DESC, l.rowid DESC", "price": "l.price_jpy IS NULL, l.price_jpy ASC"}.get(
            sort, "l.first_seen_at DESC, l.rowid DESC"
        )
        rows = c.db.query(
            "SELECT l.*, (SELECT e.watch_names FROM deal_events e WHERE e.marketplace = l.marketplace AND "
            "e.listing_id = l.listing_id ORDER BY e.id DESC LIMIT 1) AS watch_names, "
            "(SELECT e.id FROM deal_events e WHERE e.marketplace = l.marketplace AND e.listing_id = l.listing_id "
            "AND e.kind != 'baseline' ORDER BY e.id DESC LIMIT 1) AS event_id "
            f"FROM listings l ORDER BY {order} LIMIT ?",
            (limit,),
        )
        out = []
        for r in rows:
            d = dict(r)
            d["watch_names"] = json.loads(d["watch_names"]) if d["watch_names"] else []
            d["is_fixture"] = bool(d["is_fixture"])
            d["price_is_estimated"] = bool(d["price_is_estimated"])
            out.append(d)
        return out

    where = ["1=1"] if include_baseline else ["e.kind != 'baseline'"]
    if unread_only:
        where.append("e.reviewed_at IS NULL")
    order = {
        "discovered": "e.id DESC",
        "price": "l.price_jpy IS NULL, l.price_jpy ASC",
        "discount": "CASE WHEN e.target_max_price > 0 AND l.price_jpy IS NOT NULL THEN "
        "(e.target_max_price - l.price_jpy) * 1.0 / e.target_max_price END DESC NULLS LAST, e.id DESC",
    }[sort]
    rows = c.db.query(f"{EVENT_SELECT} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?", (limit,))
    return [event_row(r) for r in rows]


@router.post("/events/{event_id}/review")
async def review_event(event_id: int, request: Request) -> dict[str, Any]:
    c = ctx(request)
    cur = c.db.execute(
        "UPDATE deal_events SET reviewed_at = COALESCE(reviewed_at, ?) WHERE id = ?", (iso(c.clock.now()), event_id)
    )
    if not cur.rowcount:
        raise HTTPException(404)
    c.bus.publish("reviewed", {"event_id": event_id})
    return {"ok": True}


@router.post("/events/review-all")
async def review_all(request: Request) -> dict[str, Any]:
    c = ctx(request)
    cur = c.db.execute(
        "UPDATE deal_events SET reviewed_at = ? WHERE reviewed_at IS NULL AND kind != 'baseline'",
        (iso(c.clock.now()),),
    )
    c.bus.publish("reviewed", {"all": True})
    return {"updated": cur.rowcount}


# ---------------- scans / benchmark ----------------
@router.get("/scans")
async def scans(request: Request, limit: int = Query(200, ge=1, le=2000), group_key: str | None = None) -> list[dict[str, Any]]:
    return ctx(request).scans.recent(limit, group_key)


@router.get("/scans/{scan_id}/items")
async def scan_items(scan_id: int, request: Request) -> list[dict[str, Any]]:
    c = ctx(request)
    s = c.db.query_one("SELECT group_key, outcome, snapshot_hash FROM scans WHERE id = ?", (scan_id,))
    if s and s["outcome"] == "no_new_snapshot" and s["snapshot_hash"]:
        # Unchanged page: items are not stored twice. Show the identical earlier snapshot instead.
        ref = c.db.query_one(
            "SELECT id FROM scans WHERE group_key = ? AND snapshot_hash = ? AND source_fresh = 1 AND id < ? "
            "ORDER BY id DESC LIMIT 1",
            (s["group_key"], s["snapshot_hash"], scan_id),
        )
        if ref:
            return [it | {"same_as_scan": ref["id"]} for it in c.scans.items(ref["id"])]
    return c.scans.items(scan_id)


@router.get("/scans.csv")
async def scans_csv(request: Request, limit: int = Query(5000, ge=1, le=100000)) -> PlainTextResponse:
    rows = ctx(request).scans.recent(limit)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=SCAN_CSV_COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in reversed(rows):
        w.writerow(r)
    return PlainTextResponse(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=mercari-hunter-scans.csv"},
    )


@router.get("/metrics")
async def metrics(request: Request, hours: float = Query(24, gt=0, le=24 * 30), group_key: str | None = None) -> dict[str, Any]:
    c = ctx(request)
    m = compute_metrics(c.db, c.clock, hours, group_key)
    m["telegram"]["duplicates_prevented"] = c.telegram.duplicates_prevented
    return m


@router.get("/metrics.csv")
async def metrics_csv(request: Request, hours: float = Query(24, gt=0, le=24 * 30)) -> PlainTextResponse:
    c = ctx(request)
    m = compute_metrics(c.db, c.clock, hours)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["metric", "n", "p50", "p95", "max"])
    for k, v in m.items():
        if isinstance(v, dict):
            w.writerow([k, v.get("n"), v.get("p50"), v.get("p95"), v.get("max")])
        else:
            w.writerow([k, "", v, "", ""])
    return PlainTextResponse(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=mercari-hunter-benchmark.csv"},
    )


@router.get("/logs")
async def logs(request: Request) -> dict[str, Any]:
    c = ctx(request)
    rate = c.db.query(
        "SELECT id, group_key, started_at, outcome, error, http_status FROM scans "
        "WHERE outcome IN ('rate_limited', 'blocked') ORDER BY id DESC LIMIT 50"
    )
    return {"records": list(reversed(ring.records))[:200], "rate_limit_events": [dict(r) for r in rate]}


# ---------------- settings ----------------
@router.get("/settings")
async def get_settings(request: Request) -> dict[str, Any]:
    c = ctx(request)
    d = c.settings.get().model_dump()
    d["companion_token_set"] = True
    d["telegram"] = c.telegram.status()
    sa = c.providers.get("searchapi")
    if sa is not None:
        per_month = {s: round(30 * 86400 / s) for s in (30, 60, 90, 120)}
        d["searchapi"] = {
            "configured": bool(getattr(sa, "configured", False)),
            "requests_this_process": getattr(sa, "requests_made", 0),
            "max_requests_per_hour": getattr(sa, "max_requests_per_hour", None),
            "requests_per_month_per_query": per_month,
            "pricing_note": "Bảng giá searchapi.io (12/2026): Developer $40/10k, Production $100/35k, BigData $250/100k request/tháng; dùng thử 100 request miễn phí.",
        }
    return d


@router.put("/settings")
async def put_settings(body: dict[str, Any], request: Request) -> dict[str, Any]:
    c = ctx(request)
    changes = {k: v for k, v in body.items() if k in EDITABLE}
    if "default_provider" in changes and changes["default_provider"] not in c.providers:
        raise HTTPException(422, "unknown provider")
    try:
        s = c.settings.update(**changes)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    c.scheduler.sync_groups()
    c.bus.publish("status", c.scheduler.status())
    return s.model_dump()


@router.post("/alerts/test")
async def test_alert(request: Request) -> dict[str, Any]:
    c = ctx(request)
    n = c.bus.publish(
        "alert",
        {
            "test": True,
            "title": "Thông báo thử — Mercari Hunter",
            "event_created_at": iso(c.clock.now()),
            "kind": "test",
        },
    )
    return {"delivered_to_dashboards": n}


# ---------------- companion (user's own browser) ----------------
@router.get("/companion/info")
async def companion_info(request: Request) -> dict[str, Any]:
    c = ctx(request)
    return {
        "install_url": "/api/companion/mercari-hunter.user.js",
        "endpoint": f"http://127.0.0.1:{c.config.port}/api/companion/ingest",
    }


@router.get("/companion/mercari-hunter.user.js")
async def companion_script(request: Request) -> PlainTextResponse:
    c = ctx(request)
    src = USERSCRIPT.read_text(encoding="utf-8")
    src = src.replace("__MH_PORT__", str(c.config.port)).replace("__MH_TOKEN__", c.settings.secret("companion_token"))
    return PlainTextResponse(src, media_type="text/javascript; charset=utf-8")


@router.post("/companion/ingest")
async def companion_ingest(
    body: CompanionBatch, request: Request, x_mh_token: str = Header(default="")
) -> dict[str, Any]:
    c = ctx(request)
    if not secrets.compare_digest(x_mh_token, c.settings.secret("companion_token")):
        raise HTTPException(401, "invalid companion token")
    if not c.scheduler.monitoring:
        raise HTTPException(409, "Giám sát đang tạm dừng — bấm Bắt đầu giám sát trên dashboard.")
    try:
        parsed = parse_search_url(body.search_url)
    except SearchUrlError as e:
        raise HTTPException(422, str(e)) from e
    st = c.settings.get()
    on_sale = parsed.query.status == "on_sale"
    listings = [li for li in (normalize_card(card, st.vnd_per_jpy, on_sale) for card in body.cards) if li]
    result = c.scheduler.ingest_external("companion", parsed.query, listings)
    result["rejected_cards"] = len(body.cards) - len(listings)
    result["currency"] = sorted({li.display_currency or "?" for li in listings})
    if not result["watches"]:
        result["warning"] = "Không có watch (companion) nào khớp URL tìm kiếm này — hãy thêm URL này vào Watchlist."
    return result


# ---------------- SSE ----------------
@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    c = ctx(request)
    q = c.bus.subscribe()

    async def gen():  # type: ignore[no-untyped-def]
        try:
            yield f"event: hello\ndata: {json.dumps({'now': iso(c.clock.now())})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15)
                    yield msg
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            c.bus.unsubscribe(q)

    return StreamingResponse(
        gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )




# ---------------- telegram ----------------
class TelegramIn(BaseModel):
    enabled: bool | None = None
    bot_token: str | None = Field(default=None, max_length=100)  # "" clears it
    chat_id: str | None = Field(default=None, max_length=40)  # "" clears it
    send_photos: bool | None = None
    price_drop: bool | None = None
    health: bool | None = None
    expire_s: int | None = Field(default=None, ge=30, le=86400)


@router.get("/telegram")
async def telegram_status(request: Request) -> dict[str, Any]:
    return ctx(request).telegram.status()


@router.put("/telegram")
async def telegram_update(body: TelegramIn, request: Request) -> dict[str, Any]:
    c = ctx(request)
    tg = c.telegram
    if body.bot_token is not None:
        try:
            tg.set_token(body.bot_token.strip() or None)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    changes: dict[str, Any] = {}
    if body.chat_id is not None:
        changes["telegram_chat_id"] = body.chat_id.strip() or None
    for k in ("send_photos", "price_drop", "health", "expire_s"):
        v = getattr(body, k)
        if v is not None:
            changes[f"telegram_{k}"] = v
    if body.enabled is not None:
        changes["telegram_enabled"] = body.enabled
    try:
        if changes:
            c.settings.update(**changes)
    except ValueError:
        raise HTTPException(422, "Chat ID không hợp lệ (số, ví dụ 123456789, hoặc @tenkenh)") from None
    if c.settings.get().telegram_enabled and not tg.configured():
        c.settings.update(telegram_enabled=False)
        raise HTTPException(422, "Cần bot token và Chat ID trước khi bật Telegram.")
    tg.settings_changed()
    return tg.status()


@router.post("/telegram/verify")
async def telegram_verify(request: Request) -> dict[str, Any]:
    c = ctx(request)
    if not c.telegram.token:
        raise HTTPException(422, "Chưa nhập bot token.")
    return await c.telegram.verify()


@router.post("/telegram/detect-chat")
async def telegram_detect_chat(request: Request) -> dict[str, Any]:
    c = ctx(request)
    if not c.telegram.token:
        raise HTTPException(422, "Chưa nhập bot token.")
    return await c.telegram.detect_chat()


@router.post("/telegram/test")
async def telegram_test(request: Request) -> dict[str, Any]:
    return await ctx(request).telegram.send_test()


@router.post("/telegram/test-deal")
async def telegram_test_deal(request: Request) -> dict[str, Any]:
    return await ctx(request).telegram.send_sample_deal()


@router.get("/telegram/outbox")
async def telegram_outbox(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    rows = ctx(request).db.query(
        "SELECT id, event_id, kind, status, attempts, created_at, detected_at, next_attempt_at, sent_at, "
        "message_id, delivery_method, last_error, queue_ms, delivery_ms, total_ms FROM telegram_outbox "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]

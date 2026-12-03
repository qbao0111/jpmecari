"""Telegram notifications. Every Telegram HTTP call is mocked (httpx.MockTransport): no real messages."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest

from app.clock import Clock
from app.logging_setup import JsonFormatter, redact
from app.models.schemas import SearchQuery
from app.notifications.base import MultiNotifier
from app.notifications.telegram import CAPTION_LIMIT, TelegramService, format_deal, mask_token
from app.services.metrics import compute_metrics
from tests.conftest import Env, L

TOKEN = "123456789:AAH-test_token_abcdefghijklmnopqrstuvw"
CHAT = "987654321"
Q = SearchQuery(keyword="IXY")


class FakeTelegram:
    """Records calls; per-method queue of (status, body) responses, default ok."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.responses: dict[str, list[Any]] = {}
        self.next_id = 100

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content or b"{}")
        self.calls.append((method, body))
        queue = self.responses.get(method)
        if queue:
            r = queue.pop(0)
            if isinstance(r, Exception):
                raise r
            code, data = r
            return httpx.Response(code, json=data)
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "mh_test_bot"}})
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": []})
        self.next_id += 1
        return httpx.Response(200, json={"ok": True, "result": {"message_id": self.next_id}})

    def methods(self) -> list[str]:
        return [m for m, _ in self.calls]


def setup(env: Env, *, enabled: bool = True, configured: bool = True) -> tuple[TelegramService, FakeTelegram]:
    fake = FakeTelegram()
    tg = TelegramService(env.db, env.settings, env.watches, env.clock, transport=httpx.MockTransport(fake.handler))
    if configured:
        tg.set_token(TOKEN)
        env.settings.update(telegram_chat_id=CHAT)
    env.settings.update(telegram_enabled=enabled)
    env.scheduler.notifier = MultiNotifier(env.scheduler.notifier, tg)
    tg.is_monitoring = lambda: env.scheduler.monitoring
    tg.acquisition = env.scheduler.acquisition_status
    env.scheduler.monitoring = True
    return tg, fake


def companion_watch(env: Env, **kw: Any):  # type: ignore[no-untyped-def]
    return env.watch(provider="companion", query=Q, **kw)


def ingest(env: Env, listings: list[Any]) -> dict[str, Any]:
    return env.scheduler.ingest_external("companion", Q, listings)


def outbox(env: Env) -> list[dict[str, Any]]:
    return [dict(r) for r in env.db.query("SELECT * FROM telegram_outbox ORDER BY id")]


def item(lid: str, **kw: Any):  # type: ignore[no-untyped-def]
    base: dict[str, Any] = {"url": f"https://jp.mercari.com/item/{lid}", "status": "on_sale"}
    base.update(kw)
    return L(lid, **base)


# ---------- connection ----------
async def test_verify_and_invalid_token(env: Env) -> None:
    tg, fake = setup(env, enabled=False)
    r = await tg.verify()
    assert r["ok"] and r["bot"] == "mh_test_bot"
    fake.responses["getMe"] = [(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})]
    r = await tg.verify()
    assert r["ok"] is False and "không hợp lệ" in r["error"] and TOKEN not in r["error"]


async def test_chat_id_discovery(env: Env) -> None:
    tg, fake = setup(env, enabled=False, configured=False)
    tg.set_token(TOKEN)
    r = await tg.detect_chat()
    assert r["candidates"] == [] and r["error"]
    start = {"update_id": 1, "message": {"text": "/start", "chat": {"id": 555111, "type": "private", "first_name": "Bảo"}}}
    group = {"update_id": 2, "message": {"text": "/start", "chat": {"id": -100, "type": "group"}}}
    fake.responses["getUpdates"] = [(200, {"ok": True, "result": [start, group]})]
    r = await tg.detect_chat()
    assert r["saved"] == "555111" and env.settings.get().telegram_chat_id == "555111"
    other = {"update_id": 3, "message": {"text": "/start", "chat": {"id": 777, "type": "private"}}}
    fake.responses["getUpdates"] = [(200, {"ok": True, "result": [start, other]})]
    r = await tg.detect_chat()
    assert r["saved"] is None and len(r["candidates"]) == 2  # ambiguous: the user must choose


# ---------- delivery ----------
async def test_text_delivery_with_button(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env, name="Canon IXY 650")
    ingest(env, [item("m1")])  # baseline
    ingest(env, [item("m2", title="Canon IXY 650 デジタルカメラ"), item("m1")])
    assert await tg.process_due() == 1
    method, body = fake.calls[-1]
    assert method == "sendMessage" and body["chat_id"] == CHAT and body["parse_mode"] == "HTML"
    assert "Canon IXY 650 デジタルカメラ" in body["text"] and "CANON IXY 650" in body["text"]
    assert body["reply_markup"]["inline_keyboard"][0][0]["url"] == "https://jp.mercari.com/item/m2"
    row = outbox(env)[0]
    assert row["status"] == "sent" and row["message_id"] == 101 and row["delivery_method"] == "text"
    assert row["kind"] == "new" and row["queue_ms"] is not None and row["total_ms"] is not None


async def test_photo_delivery_and_fallback(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("m0")])
    thumb = "https://static.mercdn.net/thumb/item/webp/m1_1.jpg"
    ingest(env, [item("m1", thumbnail_url=thumb), item("m0")])
    await tg.process_due()
    method, body = fake.calls[-1]
    assert method == "sendPhoto" and body["photo"] == thumb and len(body["caption"]) <= CAPTION_LIMIT
    assert outbox(env)[0]["delivery_method"] == "photo"

    fake.responses["sendPhoto"] = [(400, {"ok": False, "description": "Bad Request: wrong file identifier/HTTP URL specified"})]
    ingest(env, [item("m3", thumbnail_url=thumb), item("m1", thumbnail_url=thumb), item("m0")])
    await tg.process_due()
    assert fake.methods()[-2:] == ["sendPhoto", "sendMessage"]
    row = outbox(env)[-1]
    assert row["status"] == "sent" and row["delivery_method"] == "text" and "ảnh lỗi" in row["last_error"]


async def test_photos_can_be_disabled(env: Env) -> None:
    tg, fake = setup(env)
    env.settings.update(telegram_send_photos=False)
    companion_watch(env)
    ingest(env, [item("m0")])
    ingest(env, [item("m1", thumbnail_url="https://static.mercdn.net/x.jpg"), item("m0")])
    await tg.process_due()
    assert fake.methods() == ["sendMessage"]


# ---------- what gets queued ----------
def test_baseline_is_never_sent(env: Env) -> None:
    setup(env)
    companion_watch(env)
    ingest(env, [item("a"), item("b"), item("c")])
    assert outbox(env) == []


def test_multiple_watchlists_one_message(env: Env) -> None:
    setup(env)
    companion_watch(env, name="IXY rẻ")
    companion_watch(env, name="Canon compact")
    ingest(env, [item("x")])
    ingest(env, [item("new1"), item("x")])
    rows = outbox(env)
    assert len(rows) == 1
    ev = env.db.query_one("SELECT watch_names FROM deal_events WHERE id = ?", (rows[0]["event_id"],))
    assert json.loads(ev["watch_names"]) == ["IXY rẻ", "Canon compact"]


def test_duplicate_jobs_are_impossible(env: Env) -> None:
    tg, _ = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    ev = env.db.query_one("SELECT id FROM deal_events WHERE kind = 'new'")
    from app.services.pipeline import get_event

    e = get_event(env.db, ev["id"])
    assert e
    tg.dispatch([e])
    tg.dispatch([e])
    assert len(outbox(env)) == 1 and tg.duplicates_prevented == 2
    # Seeing the same listing again creates no new event and no job.
    ingest(env, [item("n"), item("x"), item("zz")])
    assert [r["event_id"] for r in outbox(env)].count(ev["id"]) == 1


def test_global_toggle_and_no_history_on_enable(env: Env) -> None:
    tg, _ = setup(env, enabled=False)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("while_off"), item("x")])
    assert outbox(env) == []
    env.settings.update(telegram_enabled=True)
    tg.settings_changed()
    assert outbox(env) == []  # enabling does not replay old deals
    ingest(env, [item("after_on"), item("while_off"), item("x")])
    assert len(outbox(env)) == 1


def test_per_watch_toggles(env: Env) -> None:
    setup(env)
    companion_watch(env, telegram_enabled=False)
    ingest(env, [item("x")])
    ingest(env, [item("n1"), item("x")])
    assert outbox(env) == []


def test_per_watch_new_deal_toggle(env: Env) -> None:
    setup(env)
    companion_watch(env, telegram_new=False)
    ingest(env, [item("x")])
    ingest(env, [item("n1"), item("x")])
    assert outbox(env) == []


def test_price_drop_notifications(env: Env) -> None:
    setup(env)
    companion_watch(env, max_price=10000)
    ingest(env, [item("p", price=12000)])  # baseline, above max
    ingest(env, [item("p", price=9000)])  # crosses below max
    rows = outbox(env)
    assert [r["kind"] for r in rows] == ["price_drop"]


def test_price_drop_global_off(env: Env) -> None:
    setup(env)
    env.settings.update(telegram_price_drop=False)
    companion_watch(env, max_price=10000)
    ingest(env, [item("p", price=12000)])
    ingest(env, [item("p", price=9000)])
    assert outbox(env) == []


# ---------- failures ----------
async def test_429_waits_retry_after_then_sends(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    fake.responses["sendMessage"] = [(429, {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 7}})]
    await tg.process_due()
    row = outbox(env)[0]
    assert row["status"] == "pending" and row["attempts"] == 1 and "429" in row["last_error"]
    env.clock.advance(3)
    assert await tg.process_due() == 0  # not before retry_after
    env.clock.advance(5)
    await tg.process_due()
    assert outbox(env)[0]["status"] == "sent"


async def test_network_failure_bounded_backoff(env: Env) -> None:
    tg, fake = setup(env)
    env.settings.update(telegram_expire_s=3600)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    fake.responses["sendMessage"] = [httpx.ConnectError("down")] * 10
    for _ in range(8):
        await tg.process_due()
        env.clock.advance(61)
    row = outbox(env)[0]
    assert row["status"] == "failed" and row["attempts"] == 5


async def test_ambiguous_timeout_is_not_retried(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    fake.responses["sendMessage"] = [httpx.ReadTimeout("no answer")]
    await tg.process_due()
    env.clock.advance(60)
    await tg.process_due()
    assert outbox(env)[0]["status"] == "unknown" and fake.methods() == ["sendMessage"]


@pytest.mark.parametrize(
    ("code", "desc"),
    [(401, "Unauthorized"), (400, "Bad Request: chat not found"), (403, "Forbidden: bot was blocked by the user")],
)
async def test_invalid_credentials_stop_delivery(env: Env, code: int, desc: str) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("a"), item("b"), item("x")])
    fake.responses["sendMessage"] = [(code, {"ok": False, "description": desc})]
    await tg.process_due()
    statuses = sorted(r["status"] for r in outbox(env))
    assert statuses == ["failed", "pending"] and len(fake.calls) == 1  # stopped after the first
    assert tg.status()["blocked_reason"]
    tg.set_token(TOKEN)  # user fixes settings → resumes
    await tg.process_due()
    assert sorted(r["status"] for r in outbox(env)) == ["failed", "sent"]


async def test_outbox_survives_restart(env: Env) -> None:
    tg, _ = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("a"), item("b"), item("x")])
    env.db.execute("UPDATE telegram_outbox SET status = 'sending' WHERE id = 1")  # crashed mid-send
    fake2 = FakeTelegram()
    tg2 = TelegramService(env.db, env.settings, env.watches, env.clock, transport=httpx.MockTransport(fake2.handler))
    tg2.is_monitoring = lambda: True
    await tg2.start()
    await tg2.stop()  # start() recovered state; worker may or may not have run yet
    await tg2.process_due()
    rows = outbox(env)
    assert rows[0]["status"] == "unknown"  # possibly delivered: never resent
    assert rows[1]["status"] == "sent" and len(fake2.calls) == 1


async def test_stale_jobs_expire(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    env.clock.advance(301)  # default expiry 300 s (e.g. network was down)
    await tg.process_due()
    assert outbox(env)[0]["status"] == "expired" and fake.calls == []


async def test_pause_blocks_new_and_drops_queued(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    env.scheduler.set_monitoring(False)
    await tg.process_due()
    assert outbox(env)[0]["status"] == "cancelled" and fake.calls == []
    from app.services.pipeline import get_event

    ev = get_event(env.db, 2) or get_event(env.db, 1)
    assert ev
    tg.dispatch([ev | {"event_id": 999}])  # paused: nothing queued
    assert len(outbox(env)) == 1


async def test_disabling_telegram_cancels_pending(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    env.settings.update(telegram_enabled=False)
    tg.settings_changed()
    env.settings.update(telegram_enabled=True)
    await tg.process_due()
    assert outbox(env)[0]["status"] == "cancelled" and fake.calls == []


async def test_worker_delivers_immediately_without_next_scan(env: Env) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    await tg.start()
    try:
        await asyncio.sleep(0.05)
        ingest(env, [item("n"), item("x")])
        for _ in range(100):
            if fake.calls:
                break
            await asyncio.sleep(0.01)
    finally:
        await tg.stop()
    assert fake.methods() == ["sendMessage"] and outbox(env)[0]["status"] == "sent"


async def test_test_notification(env: Env) -> None:
    tg, fake = setup(env, enabled=False)
    r = await tg.send_test()
    assert r["ok"] and fake.methods() == ["sendMessage"] and "tin nhắn thử" in fake.calls[0][1]["text"]
    tg2, _ = setup(env, configured=False)
    env.settings.update(telegram_chat_id=None)
    tg2.set_token(None)
    assert (await tg2.send_test())["ok"] is False


async def test_sample_deal_resends_a_real_deal_labelled(env: Env) -> None:
    tg, fake = setup(env, enabled=False)
    assert (await tg.send_sample_deal())["ok"] is False  # nothing detected yet
    companion_watch(env, name="IXY")
    ingest(env, [item("m9", title="Canon IXY 650 本体", thumbnail_url="https://static.mercdn.net/t.jpg")])  # baseline only
    r = await tg.send_sample_deal()
    method, body = fake.calls[-1]
    assert r["ok"] and r["method"] == "photo" and method == "sendPhoto"
    assert "TIN THỬ" in body["caption"] and "Canon IXY 650 本体" in body["caption"]
    assert compute_metrics(env.db, env.clock, 1)["telegram"]["sent"] == 0  # not counted as a real delivery


async def test_quiet_night_is_not_a_health_alert(env: Env) -> None:
    """Page keeps refreshing but nothing new is listed: no_new_snapshot batches = source alive, no alert."""
    tg, fake = setup(env)
    env.settings.update(telegram_health=True)
    companion_watch(env)
    page = [item("a"), item("b")]
    ingest(env, page)
    tg.check_health()
    for _ in range(60):  # 20 min of identical refreshes every 20 s
        env.clock.advance(20)
        assert ingest(env, page)["fresh"] is False
        tg.check_health()
    await tg.process_due()
    assert fake.calls == []
    assert env.scheduler.acquisition_status()["providers"][0]["receiving_fresh_data"] is True


async def test_health_notification_on_stale_source(env: Env) -> None:
    tg, fake = setup(env)
    env.settings.update(telegram_health=True)
    companion_watch(env)
    ingest(env, [item("x")])
    tg.check_health()  # receiving → remembered
    env.clock.advance(3600)
    tg.check_health()  # stale now
    await tg.process_due()
    assert fake.methods() == ["sendMessage"] and "không còn nhận dữ liệu" in fake.calls[0][1]["text"]


# ---------- security ----------
async def test_token_never_leaks(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    tg, fake = setup(env)
    companion_watch(env)
    ingest(env, [item("x")])
    ingest(env, [item("n"), item("x")])
    fake.responses["sendMessage"] = [httpx.ConnectError(f"failed https://api.telegram.org/bot{TOKEN}/sendMessage")]
    with caplog.at_level(logging.WARNING):
        await tg.process_due()
    st = json.dumps(tg.status())
    assert TOKEN not in st and tg.status()["token_masked"] == mask_token(TOKEN) == "123456789:…tuvw"
    assert all(TOKEN not in (r["last_error"] or "") for r in outbox(env))
    fmt = JsonFormatter()
    assert all(TOKEN not in fmt.format(r) for r in caplog.records)
    assert TOKEN not in redact(f"https://api.telegram.org/bot{TOKEN}/getMe")


def test_api_masks_token_and_requires_config(tmp_path: Any) -> None:
    from fastapi.testclient import TestClient

    from app.clock import FakeClock
    from app.main import create_app
    from tests.conftest import make_config

    fake = FakeTelegram()
    app = create_app(make_config(tmp_path), clock=FakeClock(), run_scheduler=False,
                     telegram_transport=httpx.MockTransport(fake.handler))
    with TestClient(app) as c:
        assert c.put("/api/telegram", json={"enabled": True}).status_code == 422
        assert c.put("/api/telegram", json={"bot_token": "nope"}).status_code == 422
        r = c.put("/api/telegram", json={"bot_token": TOKEN, "chat_id": CHAT}).json()
        assert r["token_masked"] == "123456789:…tuvw" and r["chat_id"] == CHAT
        r = c.put("/api/telegram", json={"enabled": True}).json()
        assert r["enabled"] and r["active"]
        for path in ("/api/telegram", "/api/settings"):
            assert TOKEN not in c.get(path).text
        assert c.post("/api/telegram/verify").json()["ok"]
        assert c.post("/api/telegram/test").json()["ok"]
        assert c.put("/api/settings", json={"telegram_enabled": False}).json()["telegram_enabled"] is True  # not editable there
        assert c.put("/api/telegram", json={"chat_id": "abc def"}).status_code == 422
        m = c.get("/api/metrics").json()["telegram"]
        assert "delivery_ms" in m and "duplicates_prevented" in m


# ---------- formatting ----------
def _ev(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "new", "watch_names": ["Canon IXY 650"], "title": "Canon IXY 650 デジタルカメラ",
        "price_jpy": 18000, "price_is_estimated": False, "display_price": None, "display_currency": None,
        "target_max_price": 22000, "target_currency": "JPY", "status": "on_sale", "condition": None,
        "event_created_at": "2026-12-03T17:25:18.000Z", "created_at_source": None, "is_fixture": False,
        "url": "https://jp.mercari.com/item/m123",
    }
    base.update(kw)
    return base


def test_message_matches_spec_example() -> None:
    msg = format_deal(_ev(), vnd_per_jpy=172.7)
    assert msg.splitlines()[0] == "<b>🚨 DEAL MỚI — CANON IXY 650</b>"
    assert "📷 Canon IXY 650 デジタルカメラ" in msg
    assert "💴 Giá: ¥18,000" in msg and "🇻🇳 ~3,108,600đ (ước tính" in msg
    assert "🎯 Giá mục tiêu: ¥22,000" in msg and "📉 Thấp hơn mục tiêu: 18.2%" in msg
    assert "🟢 Tình trạng bán: Đang bán" in msg
    assert "🕒 Phát hiện: 00:25:18 04/12 (giờ VN)" in msg  # 17:25 UTC = 00:25 next day in Vietnam
    assert "🔎 Watchlist: Canon IXY 650" in msg and "https://jp.mercari.com/item/m123" in msg
    assert "Tình trạng hàng" not in msg  # unknown condition is not invented
    assert "Người bán đăng" not in msg  # discovery ≠ publication


def test_vnd_display_price_and_estimates() -> None:
    msg = format_deal(_ev(price_jpy=18000, price_is_estimated=True, display_price=3100000, display_currency="VND",
                          target_max_price=3500000, target_currency="VND"), vnd_per_jpy=172.2)
    assert "💴 Giá: ~¥18,000 (ước tính từ giá VND)" in msg
    assert "🇻🇳 3,100,000đ (giá Mercari hiển thị)" in msg
    assert "🎯 Giá mục tiêu: 3,500,000đ" in msg and "📉 Thấp hơn mục tiêu: 11.4%" in msg and "11.4% (ước tính)" not in msg
    no_rate = format_deal(_ev(), vnd_per_jpy=None)
    assert "🇻🇳" not in no_rate


def test_html_escaping_unicode_and_length_limits() -> None:
    title = "【美品】<b>Canon</b> & IXY 650 \"シルバー\" " + "デジカメ" * 400
    msg = format_deal(_ev(title=title, condition="good", created_at_source="2026-12-03T17:00:00.000Z"), 170.0, CAPTION_LIMIT)
    assert len(msg) <= CAPTION_LIMIT
    assert "&lt;b&gt;Canon&lt;/b&gt; &amp; IXY" in msg and "<b>Canon</b>" not in msg
    assert "【美品】" in msg and "…" in msg
    assert "🏷 Tình trạng hàng: 目立った傷や汚れなし" in msg and "📅 Người bán đăng: 00:00:00 04/12" in msg
    assert len(format_deal(_ev(title=title), 170.0, 4096)) <= 4096


def test_fixture_deals_are_labelled_synthetic() -> None:
    assert "DỮ LIỆU MẪU" in format_deal(_ev(is_fixture=True), None)


def test_price_drop_header_and_metrics(env: Env) -> None:
    assert format_deal(_ev(kind="price_drop"), None).startswith("<b>📉 GIẢM GIÁ")
    m = compute_metrics(env.db, env.clock, 1)["telegram"]
    assert m["sent"] == 0 and m["queue_ms"]["n"] == 0


def test_queueing_is_fast_with_real_clock(env: Env) -> None:
    """Internal queue latency target < 100 ms: measure dispatch of a 50-deal batch."""
    env.clock = Clock()  # type: ignore[assignment]
    tg, _ = setup(env)
    tg.clock = Clock()
    w = companion_watch(env)
    events = [
        {"event_id": i, "kind": "new", "watch_ids": [w.id], "event_created_at": None} for i in range(1, 51)
    ]
    env.db.execute("PRAGMA foreign_keys = OFF")
    import time

    t0 = time.perf_counter()
    tg.dispatch(events)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert len(outbox(env)) == 50 and elapsed_ms < 100

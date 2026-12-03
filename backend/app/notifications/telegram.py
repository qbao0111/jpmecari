"""Telegram notifications through the official Bot API (getMe, getUpdates, sendMessage, sendPhoto).

Local only: the backend calls api.telegram.org outbound; no webhook, no public endpoint.

Flow: deal event (pipeline) → `dispatch()` inserts one row per event into `telegram_outbox`
(UNIQUE dedup_key = "event:<id>", so duplicates are impossible at the DB level) and wakes the
worker → the worker delivers newest-first, outside the ingest path.

Delivery semantics (at-most-once for ambiguous cases, NOT exactly-once):
- Telegram answered with an error → classified: 429 waits retry_after; 5xx / connect errors retry
  with exponential backoff (bounded); 401 / chat not found / bot blocked stop delivery until the
  settings change.
- No answer after the request was sent (read timeout, dropped connection) → `unknown`, never
  retried, because Telegram may already have delivered it.
- Jobs older than `telegram_expire_s` (default 5 min) are expired instead of sent late.
- A job left in `sending` by a crash/restart becomes `unknown` (not resent).
"""

from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import re
import uuid
from collections.abc import Callable
from datetime import timedelta, timezone
from typing import Any

import httpx

from app.clock import Clock, iso, parse_iso
from app.db import Database
from app.logging_setup import redact, register_secret
from app.matching.engine import price_in
from app.models.schemas import CONDITION_LABELS_JA
from app.notifications.base import Notifier
from app.repositories.settings import SettingsRepository
from app.repositories.watches import WatchRepository
from app.services.pipeline import get_event

log = logging.getLogger("mh.telegram")
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx logs request URLs, which contain the token

API_BASE = "https://api.telegram.org"
VN_TZ = timezone(timedelta(hours=7), "ICT")  # Asia/Ho_Chi_Minh (no DST); avoids needing tzdata on Windows
CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096
MAX_ATTEMPTS = 5
EXPIRING_KINDS = ("new", "price_drop", "health")
DEAL_KINDS = ("new", "price_drop")
TOKEN_RE = re.compile(r"^\d{5,12}:[A-Za-z0-9_-]{30,60}$")
CHAT_RE = re.compile(r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$")


class TelegramError(Exception):
    """kind: auth | chat | bad_request | rate_limited | transient | ambiguous"""

    def __init__(self, message: str, kind: str, code: int | None = None, retry_after: float | None = None) -> None:
        super().__init__(redact(message))
        self.kind = kind
        self.code = code
        self.retry_after = retry_after


def mask_token(token: str | None) -> str | None:
    if not token:
        return None
    head = token.split(":", 1)[0]
    return f"{head}:…{token[-4:]}"


class TelegramClient:
    def __init__(self, token: str, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 10.0) -> None:
        self.token = token
        register_secret(token)
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=5.0), transport=transport, follow_redirects=False
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        url = f"{API_BASE}/bot{self.token}/{method}"
        try:
            r = await self._http.post(url, json=payload or {})
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            # The request never reached Telegram: safe to retry.
            raise TelegramError(f"{method}: không kết nối được Telegram ({type(e).__name__})", "transient") from None
        except httpx.TransportError as e:
            # Sent, but no (complete) answer: Telegram may have delivered it.
            raise TelegramError(f"{method}: không nhận được phản hồi ({type(e).__name__})", "ambiguous") from None
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 200 and data.get("ok"):
            return data.get("result")
        desc = str(data.get("description") or r.reason_phrase or "")
        code = r.status_code
        msg = f"{method}: HTTP {code} {desc}"
        if code == 429:
            retry = (data.get("parameters") or {}).get("retry_after")
            raise TelegramError(msg, "rate_limited", code, float(retry) if retry is not None else 5.0)
        if code in (401, 404):
            raise TelegramError(f"{method}: bot token không hợp lệ (HTTP {code})", "auth", code)
        if code == 403:
            raise TelegramError(f"{msg} — bot bị chặn hoặc chưa được /start", "chat", code)
        if code == 400 and ("chat not found" in desc.lower() or "chat_id is empty" in desc.lower()):
            raise TelegramError(f"{method}: Chat ID không tồn tại — hãy gửi /start cho bot rồi dò lại", "chat", code)
        if code >= 500:
            raise TelegramError(msg, "transient", code)
        raise TelegramError(msg, "bad_request", code)


# ---------------- formatting ----------------
def _e(s: Any) -> str:
    return html.escape(str(s), quote=False)


def _yen(v: int) -> str:
    return f"¥{v:,}"


def _vnd(v: int) -> str:
    return f"{v:,}đ"


def vn_time(ts: str | None) -> str:
    if not ts:
        return "—"
    return parse_iso(ts).astimezone(VN_TZ).strftime("%H:%M:%S %d/%m")


def _money(v: int, cur: str | None) -> str:
    return _vnd(v) if cur == "VND" else _yen(v)


def format_deal(ev: dict[str, Any], vnd_per_jpy: float | None, limit: int = CAPTION_LIMIT) -> str:
    """Compact Vietnamese HTML message. Japanese title kept as-is; estimates labelled."""
    kind = ev.get("kind", "new")
    names = [str(n) for n in ev.get("watch_names") or []]
    header = ("📉 GIẢM GIÁ" if kind == "price_drop" else "🚨 DEAL MỚI") + (f" — {' · '.join(names).upper()}" if names else "")
    jpy = ev.get("price_jpy")
    jpy_est = bool(ev.get("price_is_estimated"))
    vnd_shown = ev.get("display_price") if ev.get("display_currency") == "VND" else None

    lines: list[str] = []
    if ev.get("is_sample"):
        lines.append("🧪 <b>TIN THỬ</b> — deal thật đã phát hiện trước đó, gửi lại để kiểm tra (không phải tin mới)")
    if ev.get("is_fixture"):
        lines.append("🧪 <b>DỮ LIỆU MẪU — không phải tin Mercari thật</b>")
    lines.append(f"<b>{_e(header)}</b>")
    title_idx = len(lines)
    lines.append("")  # title placeholder
    if jpy is not None:
        lines.append(f"💴 Giá: {'~' if jpy_est else ''}{_yen(int(jpy))}{' (ước tính từ giá VND)' if jpy_est else ''}")
    if vnd_shown is not None:
        lines.append(f"🇻🇳 {_vnd(int(vnd_shown))} (giá Mercari hiển thị)")
    elif jpy is not None and vnd_per_jpy:
        lines.append(f"🇻🇳 ~{_vnd(round(int(jpy) * vnd_per_jpy))} (ước tính, 1¥ = {vnd_per_jpy:g}đ)")
    if jpy is None and vnd_shown is None:
        lines.append("💴 Giá: không rõ")
    target, tcur = ev.get("target_max_price"), ev.get("target_currency")
    if target:
        lines.append(f"🎯 Giá mục tiêu: {_money(int(target), tcur)}")
        p = price_in(ev, tcur or "JPY", vnd_per_jpy)
        if p is not None and p <= target:
            est = (tcur == "VND" and vnd_shown is None) or (tcur != "VND" and jpy_est)
            lines.append(f"📉 Thấp hơn mục tiêu: {(target - p) * 100 / target:.1f}%{' (ước tính)' if est else ''}")
    status = ev.get("status")
    lines.append(
        {"on_sale": "🟢 Tình trạng bán: Đang bán", "sold": "🔴 Tình trạng bán: Đã bán",
         "trading": "🟠 Tình trạng bán: Đang giao dịch"}.get(str(status), "⚪ Tình trạng bán: Không rõ")
    )
    cond = ev.get("condition")
    if cond in CONDITION_LABELS_JA:
        lines.append(f"🏷 Tình trạng hàng: {_e(CONDITION_LABELS_JA[cond])}")
    lines.append(f"🕒 Phát hiện: {vn_time(ev.get('event_created_at'))} (giờ VN)")
    if ev.get("created_at_source"):
        lines.append(f"📅 Người bán đăng: {vn_time(ev['created_at_source'])} (giờ VN)")
    if names:
        lines.append(f"🔎 Watchlist: {_e(', '.join(names))}")
    url = ev.get("url")
    if url:
        lines.append(f'🔗 <a href="{html.escape(str(url), quote=True)}">{_e(url)}</a>')

    def render(title: str) -> str:
        out = list(lines)
        out[title_idx] = f"📷 {_e(title)}"
        return "\n".join(out)

    title = str(ev.get("title") or "")
    msg = render(title)
    if len(msg) > limit:
        overflow = len(msg) - limit
        keep = max(0, len(title) - overflow - 1)
        msg = render(title[:keep] + "…")
        if len(msg) > limit:  # extreme case: drop the title entirely
            msg = render("…")[:limit]
    return msg


def deal_button(ev: dict[str, Any]) -> dict[str, Any] | None:
    url = str(ev.get("url") or "")
    if not url.startswith(("https://jp.mercari.com/item/", "https://jp.mercari.com/shops/product/")):
        return None
    return {"inline_keyboard": [[{"text": "🛒 Xem trên Mercari", "url": url}]]}


# ---------------- service ----------------
class TelegramService(Notifier):
    name = "telegram"

    def __init__(
        self,
        db: Database,
        settings: SettingsRepository,
        watches: WatchRepository,
        clock: Clock,
        transport: httpx.AsyncBaseTransport | None = None,
        env_token: str | None = None,
        env_chat_id: str | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.watches = watches
        self.clock = clock
        self.transport = transport
        self.is_monitoring: Callable[[], bool] = lambda: True
        self.acquisition: Callable[[], dict[str, Any]] | None = None
        self.duplicates_prevented = 0
        self.blocked_reason: str | None = None
        self.connection: dict[str, Any] = {"ok": None}
        self._client: TelegramClient | None = None
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._health_prev: dict[str, bool] = {}
        self._health_checked = 0.0
        # Seed from .env once (the dashboard can change it later).
        if env_token and TOKEN_RE.match(env_token) and not self.token:
            self.settings.set_secret("telegram_bot_token", env_token)
        if env_chat_id and CHAT_RE.match(env_chat_id) and not self.settings.get().telegram_chat_id:
            self.settings.update(telegram_chat_id=env_chat_id)
        register_secret(self.token)

    # ----- configuration -----
    @property
    def token(self) -> str | None:
        return self.settings.get_secret("telegram_bot_token")

    def configured(self) -> bool:
        return bool(self.token and self.settings.get().telegram_chat_id)

    def active(self) -> bool:
        return self.settings.get().telegram_enabled and self.configured()

    def client(self) -> TelegramClient:
        token = self.token
        if not token:
            raise TelegramError("Chưa nhập bot token", "auth")
        if self._client is None or self._client.token != token:
            old = self._client
            self._client = TelegramClient(token, self.transport)
            if old:
                asyncio.ensure_future(old.aclose())
        return self._client

    def set_token(self, token: str | None) -> None:
        if token and not TOKEN_RE.match(token):
            raise ValueError("Bot token không đúng định dạng (ví dụ 123456789:AA…)")
        self.settings.set_secret("telegram_bot_token", token or None)
        register_secret(token)
        self.blocked_reason = None
        self.connection = {"ok": None}

    def wake(self) -> None:
        self._wake.set()

    def settings_changed(self) -> None:
        self.blocked_reason = None
        if not self.active():
            self.cancel_pending("telegram tắt hoặc chưa cấu hình")
        self._wake.set()

    # ----- queueing (called synchronously from the scan path; must be fast) -----
    def dispatch(self, events: list[dict[str, Any]]) -> str | None:
        if not events or not self.active() or not self.is_monitoring():
            return None
        s = self.settings.get()
        watch_map = {w.id: w for w in self.watches.list()}
        now = self.clock.now()
        ts = iso(now)
        queued = 0
        with self.db.tx() as c:
            for ev in events:
                ws = [watch_map[i] for i in ev.get("watch_ids", []) if i in watch_map]
                ws = [w for w in ws if w.telegram_enabled]
                if ev["kind"] == "new":
                    wanted = any(w.telegram_new for w in ws)
                elif ev["kind"] == "price_drop":
                    wanted = s.telegram_price_drop and any(w.telegram_price_drop for w in ws)
                else:
                    wanted = False  # baseline and anything else: never
                if not wanted:
                    continue
                detected = ev.get("event_created_at") or ts
                queue_ms = max(0.0, (now - parse_iso(detected)).total_seconds() * 1000)
                cur = c.execute(
                    "INSERT OR IGNORE INTO telegram_outbox (event_id, kind, dedup_key, status, created_at, detected_at, "
                    "next_attempt_at, queue_ms) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)",
                    (ev["event_id"], ev["kind"], f"event:{ev['event_id']}", ts, detected, ts, round(queue_ms, 2)),
                )
                if cur.rowcount:
                    queued += 1
                else:
                    self.duplicates_prevented += 1
        if queued:
            self._wake.set()
        return None

    def enqueue_text(self, kind: str, text: str, dedup_key: str | None = None) -> int | None:
        ts = iso(self.clock.now())
        cur = self.db.execute(
            "INSERT OR IGNORE INTO telegram_outbox (kind, dedup_key, payload, status, created_at, detected_at, "
            "next_attempt_at, queue_ms) VALUES (?, ?, ?, 'pending', ?, ?, ?, 0)",
            (kind, dedup_key or f"{kind}:{uuid.uuid4().hex}", text, ts, ts, ts),
        )
        self._wake.set()
        return int(cur.lastrowid or 0) if cur.rowcount else None

    def cancel_pending(self, reason: str, kinds: tuple[str, ...] | None = None) -> int:
        sql = "UPDATE telegram_outbox SET status = 'cancelled', last_error = ? WHERE status = 'pending'"
        params: list[Any] = [reason]
        if kinds:
            sql += f" AND kind IN ({','.join('?' * len(kinds))})"
            params += list(kinds)
        return self.db.execute(sql, params).rowcount

    # ----- worker -----
    async def start(self) -> None:
        # A job caught mid-send by a crash may already be delivered: never resend it.
        self.db.execute(
            "UPDATE telegram_outbox SET status = 'unknown', last_error = 'bị gián đoạn khi đang gửi (khởi động lại)' "
            "WHERE status = 'sending'"
        )
        self._task = asyncio.create_task(self._run(), name="telegram-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._client:
            await self._client.aclose()
            self._client = None

    async def _run(self) -> None:
        while True:
            self._wake.clear()
            try:
                await self.process_due()
                if self.clock.perf() - self._health_checked >= 30:
                    self._health_checked = self.clock.perf()
                    self.check_health()
            except Exception:  # noqa: BLE001 — the worker must survive anything
                log.exception("telegram worker iteration failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=self._next_delay())

    def _next_delay(self) -> float:
        r = self.db.query_one("SELECT MIN(next_attempt_at) t FROM telegram_outbox WHERE status = 'pending'")
        if not r or not r["t"]:
            return 30.0
        return max(0.05, min(30.0, (parse_iso(r["t"]) - self.clock.now()).total_seconds()))

    async def process_due(self) -> int:
        s = self.settings.get()
        if not self.active():
            self.cancel_pending("telegram tắt hoặc chưa cấu hình")
            return 0
        if not self.is_monitoring():
            self.cancel_pending("giám sát đang tạm dừng", DEAL_KINDS + ("health",))
        now = self.clock.now()
        cutoff = iso(now - timedelta(seconds=s.telegram_expire_s))
        self.db.execute(
            f"UPDATE telegram_outbox SET status = 'expired', last_error = 'quá hạn {s.telegram_expire_s}s' "
            f"WHERE status = 'pending' AND kind IN ({','.join('?' * len(EXPIRING_KINDS))}) AND detected_at < ?",
            (*EXPIRING_KINDS, cutoff),
        )
        if self.blocked_reason:
            return 0  # waits for a settings change; pending jobs expire meanwhile
        rows = self.db.query(
            "SELECT * FROM telegram_outbox WHERE status = 'pending' AND next_attempt_at <= ? "
            "ORDER BY detected_at DESC, id DESC LIMIT 20",  # newest deals first
            (iso(now),),
        )
        done = 0
        for row in rows:
            claimed = self.db.execute(
                "UPDATE telegram_outbox SET status = 'sending', attempts = attempts + 1 WHERE id = ? AND status = 'pending'",
                (row["id"],),
            ).rowcount
            if not claimed:
                continue
            await self._attempt(dict(row) | {"attempts": row["attempts"] + 1})
            done += 1
            if self.blocked_reason:
                break
        return done

    async def _attempt(self, row: dict[str, Any]) -> str:
        """Row is already in `sending`. Sends once and records the outcome. Returns the new status."""
        method_used = "text"
        note: str | None = None
        try:
            if row["kind"] in DEAL_KINDS or row["kind"] == "sample":
                msg_id, method_used, note = await self._send_deal(row)
            else:
                res = await self.client().call(
                    "sendMessage",
                    {"chat_id": self.settings.get().telegram_chat_id, "text": row["payload"] or "", "parse_mode": "HTML"},
                )
                msg_id = int(res["message_id"])
        except TelegramError as e:
            return self._record_failure(row, e)
        sent = self.clock.now()
        delivery_ms = (sent - parse_iso(row["created_at"])).total_seconds() * 1000
        total_ms = (sent - parse_iso(row["detected_at"])).total_seconds() * 1000
        self.db.execute(
            "UPDATE telegram_outbox SET status = 'sent', sent_at = ?, message_id = ?, delivery_method = ?, "
            "delivery_ms = ?, total_ms = ?, last_error = ? WHERE id = ?",
            (iso(sent), msg_id, method_used, round(delivery_ms, 2), round(total_ms, 2), note, row["id"]),
        )
        self.connection = {"ok": True, "checked_at": iso(sent), **{k: v for k, v in self.connection.items() if k == "bot"}}
        return "sent"

    async def _send_deal(self, row: dict[str, Any]) -> tuple[int, str, str | None]:
        ev = get_event(self.db, row["event_id"]) if row["event_id"] else None
        if not ev:
            raise TelegramError("sự kiện deal không còn trong DB", "bad_request")
        if row["kind"] == "sample":
            ev["is_sample"] = True
        s = self.settings.get()
        chat = s.telegram_chat_id
        markup = deal_button(ev)
        note = None
        if s.telegram_send_photos and ev.get("thumbnail_url"):
            payload: dict[str, Any] = {
                "chat_id": chat, "photo": ev["thumbnail_url"], "caption": format_deal(ev, s.vnd_per_jpy, CAPTION_LIMIT),
                "parse_mode": "HTML",
            }
            if markup:
                payload["reply_markup"] = markup
            try:
                res = await self.client().call("sendPhoto", payload)
                return int(res["message_id"]), "photo", None
            except TelegramError as e:
                if e.kind not in ("bad_request", "transient"):
                    raise  # auth/chat/429/ambiguous: falling back could duplicate or is pointless
                note = f"ảnh lỗi, đã gửi dạng chữ: {e}"
        payload = {"chat_id": chat, "text": format_deal(ev, s.vnd_per_jpy, TEXT_LIMIT), "parse_mode": "HTML"}
        if markup:
            payload["reply_markup"] = markup
        res = await self.client().call("sendMessage", payload)
        return int(res["message_id"]), "text", note

    def _record_failure(self, row: dict[str, Any], e: TelegramError) -> str:
        now = self.clock.now()
        err = str(e)
        status, next_at = "failed", None
        if e.kind == "ambiguous":
            status = "unknown"
        elif e.kind in ("rate_limited", "transient") and row["attempts"] < MAX_ATTEMPTS:
            wait = e.retry_after if e.kind == "rate_limited" and e.retry_after else min(60.0, 2.0 ** row["attempts"])
            status, next_at = "pending", iso(now + timedelta(seconds=wait))
        elif e.kind in ("auth", "chat"):
            self.blocked_reason = err
            self.connection = {"ok": False, "error": err, "checked_at": iso(now)}
        self.db.execute(
            "UPDATE telegram_outbox SET status = ?, last_error = ?, next_attempt_at = COALESCE(?, next_attempt_at) WHERE id = ?",
            (status, err, next_at, row["id"]),
        )
        log.warning("telegram delivery problem", extra={"outbox_id": row["id"], "status": status, "error": err})
        return status

    # ----- explicit user actions -----
    async def verify(self) -> dict[str, Any]:
        try:
            me = await self.client().call("getMe")
        except TelegramError as e:
            self.connection = {"ok": False, "error": str(e), "checked_at": iso(self.clock.now())}
            return self.connection
        self.connection = {"ok": True, "bot": me.get("username"), "checked_at": iso(self.clock.now())}
        self.blocked_reason = None
        return self.connection

    async def detect_chat(self) -> dict[str, Any]:
        """Find chats that sent /start to the bot. Saves it when exactly one is found."""
        try:
            updates = await self.client().call("getUpdates", {"limit": 100, "allowed_updates": ["message"]})
        except TelegramError as e:
            return {"ok": False, "error": str(e), "candidates": []}
        found: dict[str, dict[str, Any]] = {}
        for u in updates or []:
            m = u.get("message") or {}
            text = str(m.get("text") or "")
            chat = m.get("chat") or {}
            if text.startswith("/start") and chat.get("type") == "private" and chat.get("id") is not None:
                name = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
                found[str(chat["id"])] = {"chat_id": str(chat["id"]), "name": name, "username": chat.get("username")}
        cands = list(found.values())
        saved = None
        if len(cands) == 1:
            saved = cands[0]["chat_id"]
            self.settings.update(telegram_chat_id=saved)
            self.blocked_reason = None
        return {"ok": True, "candidates": cands, "saved": saved,
                "error": None if cands else "Chưa thấy tin /start nào. Mở bot trên Telegram, bấm Start rồi thử lại."}

    async def send_test(self) -> dict[str, Any]:
        if not self.configured():
            return {"ok": False, "status": "failed", "error": "Cần bot token và Chat ID trước."}
        self.blocked_reason = None
        ts = iso(self.clock.now())
        text = (
            "✅ <b>Mercari Hunter</b> — tin nhắn thử\n"
            f"🕒 {vn_time(ts)} (giờ VN)\n"
            "Nếu bạn thấy tin này, Telegram đã kết nối đúng."
        )
        cur = self.db.execute(
            "INSERT INTO telegram_outbox (kind, dedup_key, payload, status, attempts, created_at, detected_at, "
            "next_attempt_at, queue_ms) VALUES ('test', ?, ?, 'sending', 1, ?, ?, ?, 0)",
            (f"test:{uuid.uuid4().hex}", text, ts, ts, ts),
        )
        r = self.db.query_one("SELECT * FROM telegram_outbox WHERE id = ?", (cur.lastrowid,))
        assert r is not None
        row = dict(r)
        status = await self._attempt(row)
        o = self.db.query_one("SELECT status, last_error, delivery_ms FROM telegram_outbox WHERE id = ?", (row["id"],))
        out = dict(o) if o else {"last_error": None, "delivery_ms": None}
        return {"ok": status == "sent", "status": status, "error": out["last_error"], "delivery_ms": out["delivery_ms"]}

    async def send_sample_deal(self) -> dict[str, Any]:
        """Re-send the most recent REAL detected deal (labelled TIN THỬ) through the normal deal path."""
        if not self.configured():
            return {"ok": False, "status": "failed", "error": "Cần bot token và Chat ID trước."}
        r = self.db.query_one(
            "SELECT e.id FROM deal_events e JOIN listings l ON l.marketplace = e.marketplace AND l.listing_id = e.listing_id "
            "ORDER BY l.is_fixture ASC, (e.kind != 'baseline') DESC, (l.thumbnail_url IS NOT NULL) DESC, e.id DESC LIMIT 1"
        )
        if not r:
            return {"ok": False, "status": "failed", "error": "Chưa có deal nào trong DB để gửi thử. Hãy quét ít nhất một lần."}
        self.blocked_reason = None
        ts = iso(self.clock.now())
        cur = self.db.execute(
            "INSERT INTO telegram_outbox (event_id, kind, dedup_key, status, attempts, created_at, detected_at, "
            "next_attempt_at, queue_ms) VALUES (?, 'sample', ?, 'sending', 1, ?, ?, ?, 0)",
            (r["id"], f"sample:{uuid.uuid4().hex}", ts, ts, ts),
        )
        row_ = self.db.query_one("SELECT * FROM telegram_outbox WHERE id = ?", (cur.lastrowid,))
        assert row_ is not None
        status = await self._attempt(dict(row_))
        o = self.db.query_one("SELECT last_error, delivery_ms, delivery_method FROM telegram_outbox WHERE id = ?", (cur.lastrowid,))
        out = dict(o) if o else {}
        return {"ok": status == "sent", "status": status, "error": out.get("last_error"),
                "delivery_ms": out.get("delivery_ms"), "method": out.get("delivery_method")}

    # ----- health notifications -----
    def check_health(self) -> None:
        s = self.settings.get()
        if not (self.active() and s.telegram_health and self.acquisition and self.is_monitoring()):
            self._health_prev = {}
            return
        acq = self.acquisition()
        for p in acq.get("providers", []):
            if p.get("acquisition") in ("synthetic", "none"):
                continue
            name, receiving = p["provider"], bool(p.get("receiving_fresh_data"))
            prev = self._health_prev.get(name)
            self._health_prev[name] = receiving
            if prev is None or prev == receiving:
                continue
            minute = iso(self.clock.now())[:16]
            if receiving:
                text = f"✅ <b>Mercari Hunter</b>: {_e(p.get('label') or name)} đã nhận dữ liệu trở lại."
            else:
                text = (
                    f"⚠️ <b>Mercari Hunter</b>: không còn nhận dữ liệu từ {_e(p.get('label') or name)}.\n"
                    f"Lần cuối nhận: {vn_time(p.get('last_batch_at') or p.get('last_fresh_snapshot_at'))} (giờ VN). "
                    "Kiểm tra tab Mercari / extension tự refresh."
                )
            self.enqueue_text("health", text, f"health:{name}:{int(receiving)}:{minute}")

    # ----- status -----
    def status(self) -> dict[str, Any]:
        s = self.settings.get()
        counts = {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) n FROM telegram_outbox GROUP BY status")}
        last = self.db.query_one("SELECT MAX(sent_at) t FROM telegram_outbox WHERE status = 'sent'")
        return {
            "enabled": s.telegram_enabled,
            "token_set": bool(self.token),
            "token_masked": mask_token(self.token),
            "chat_id": s.telegram_chat_id,
            "send_photos": s.telegram_send_photos,
            "price_drop": s.telegram_price_drop,
            "health": s.telegram_health,
            "expire_s": s.telegram_expire_s,
            "active": self.active(),
            "connection": self.connection,
            "blocked_reason": self.blocked_reason,
            "last_sent_at": last["t"] if last else None,
            "pending": counts.get("pending", 0) + counts.get("sending", 0),
            "failed": counts.get("failed", 0),
            "unknown": counts.get("unknown", 0),
            "expired": counts.get("expired", 0),
            "sent": counts.get("sent", 0),
            "duplicates_prevented": self.duplicates_prevented,
        }


def outbox_metrics(db: Database, since: str) -> dict[str, Any]:
    from app.services.metrics import _stats

    rows = [dict(r) for r in db.query("SELECT * FROM telegram_outbox WHERE created_at >= ? AND kind NOT IN ('test', 'sample')", (since,))]
    sent = [r for r in rows if r["status"] == "sent"]
    deals = [r for r in rows if r["kind"] in DEAL_KINDS]
    by = {s: sum(1 for r in rows if r["status"] == s) for s in ("sent", "failed", "pending", "expired", "unknown", "cancelled")}
    return {
        "queue_ms": _stats([r["queue_ms"] for r in deals if r["queue_ms"] is not None]),
        "delivery_ms": _stats([r["delivery_ms"] for r in sent if r["delivery_ms"] is not None]),
        "total_ms": _stats([r["total_ms"] for r in sent if r["total_ms"] is not None]),
        "photo": sum(1 for r in sent if r["delivery_method"] == "photo"),
        "text": sum(1 for r in sent if r["delivery_method"] == "text"),
        **by,
    }

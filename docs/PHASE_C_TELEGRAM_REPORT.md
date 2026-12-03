# Phase C — Telegram notifications: report (2026-12-04)

## Status
Implemented and tested with a mocked Telegram API. **Live delivery to a real bot is UNVERIFIED** until the user configures their own bot and presses "Send test notification".

## What was built
- **TelegramService** (`backend/app/notifications/telegram.py`): official Bot API `getMe`, `getUpdates`, `sendMessage`, `sendPhoto`; outbound HTTPS only (no webhook / public endpoint).
- **Pipeline**: companion snapshot → normalization → matching → persistent `deal_events` → `MultiNotifier` (local SSE alert first, then Telegram outbox insert) → background worker delivers. The scan path only does one SQLite insert per deal; HTTP happens in the worker.
- **Outbox** (`telegram_outbox`, migration 005): event id, kind, status, attempts, created/next-attempt/sent timestamps, message id, delivery method (photo/text), last error, queue/delivery/total latency. `dedup_key` UNIQUE (`event:<id>`) makes duplicate jobs impossible.
- **Reliability**:
  - 429 → waits `retry_after`.
  - 5xx / connect errors → exponential backoff (2, 4, 8, 16 s…), max 5 attempts.
  - 401 / chat not found / bot blocked → stop delivering until the settings change.
  - Read timeout or dropped connection after sending → `unknown`, never resent.
  - A job left in `sending` at restart → `unknown`.
  - Jobs older than the expiry (default 5 min) → `expired`. Newest deals are sent first.
- **Behaviour rules**: no baseline notifications; enabling does not replay history; one message per listing even when several watchlists match (names merged); pause → no new jobs and queued jobs cancelled; disable → pending cancelled, nothing accumulated.
- **Message**: Vietnamese, HTML-escaped, Japanese title kept verbatim.
  - Prices: JPY, VND (estimates labelled), target, % below target (estimates labelled).
  - Status and condition (only when known); discovery time in Vietnam time (separate from the seller's posting time, which is shown only when the source provides it).
  - Watchlist names, canonical Mercari link, inline button 🛒 Xem trên Mercari.
  - Fixture deals are labelled DỮ LIỆU MẪU. Caption ≤ 1024 / text ≤ 4096 (title truncated). Photo failure → immediate text fallback.
- **Health notifications** (optional): sent when a real source stops / resumes receiving fresh data.
- **UI**:
  - Settings → Telegram: toggle, masked token, chat ID, auto-detect, verify, test, photo / price-drop / health toggles, expiry, status counters, 9-step guide.
  - Per-watch Telegram / new-deal / price-drop toggles.
  - Telegram latency and counters on Benchmark; Telegram line on Health.
- **Security**:
  - The token is a local secret in SQLite (`data/` is git-ignored).
  - API responses show only `id:…last4`; `httpx` request logging (which contains the token in the URL) is silenced; errors and logs pass through redaction.
  - Telegram cannot be enabled without a token and chat ID chosen by the user.
  - Telegram fields are not editable through the generic settings endpoint.

## Changed files
| Area | Files |
|---|---|
| Backend (new) | `app/notifications/telegram.py`, `migrations/005_telegram.sql`, `tests/test_telegram.py` |
| Backend (changed) | `notifications/base.py` (MultiNotifier), `main.py`, `config.py`, `api/routes.py`, `repositories/settings.py`, `repositories/watches.py`, `models/schemas.py`, `services/metrics.py`, `tests/test_api.py`, `tests/test_reliability.py` |
| Frontend | `components/TelegramSettings.tsx` (new), `pages/SettingsPage.tsx`, `pages/WatchlistsPage.tsx`, `pages/BenchmarkPage.tsx`, `pages/HealthPage.tsx`, `services/api.ts`, `tests/e2e/dashboard.spec.ts` |
| Docs / config | `docs/TELEGRAM_SETUP.md`, this report, `README.md`, `docs/HANDOFF.md`, `.env.example` |

## Database migration 005
Adds `watches.telegram_enabled`, `telegram_new` and `telegram_price_drop` (default 1). These are only `ALTER TABLE ADD COLUMN`, so existing baselines, history and dedup state are untouched. Also creates the `telegram_outbox` table with indexes. Retention also prunes old outbox rows.

## Tests
- Backend pytest: **166 passed**, including 34 Telegram tests with mocked HTTP. They cover:
  - verify, chat discovery, text delivery, photo delivery, photo→text fallback;
  - baseline suppression, multiple watchlists, duplicate prevention;
  - global toggle with no history replay, per-watch toggles, price drop on/off;
  - 429, network backoff, ambiguous timeout, invalid token / chat / blocked;
  - restart recovery, expiry, pause, disable, immediate worker delivery;
  - test message, health message, token redaction, API masking;
  - message format, VND estimates, HTML escaping, Japanese text, length limits, fixture label;
  - queue speed.
- ruff and mypy are clean.
- Frontend: vitest 8 passed, production build OK, Playwright e2e 4 passed (including the Telegram settings section and the acquisition banner).

## Measured performance (this PC, real clock, mocked Telegram endpoint)
60 refreshes, 10 watchlists, 30 cards per page, one new deal each:

| Metric | Telegram replying instantly | Simulated 150 ms Telegram round trip |
|---|---|---|
| Detection → queued (P50 / P95) | 7.5 / 9.2 ms | 7.7 / 11.0 ms |
| Queued → Telegram accepted (P50 / P95) | 1.5 / 2.5 ms | 163.9 / 166.8 ms |
| Detection → accepted (P50 / P95) | 8.6 / 10.8 ms | 171.6 / 173.7 ms |
| Whole companion ingest including enqueue (P50 / P95) | 8.0 / 10.5 ms | 8.6 / 13.1 ms |

- The internal queue target is < 100 ms: met.
- Telegram's network time does not slow ingestion: ingest time is unchanged with 150 ms of simulated latency.
- Real delivery latency depends on the user's network and the Telegram API. It is unmeasured until live use; it then appears on the Benchmark page.

## Limitations
- Live Telegram delivery is unverified (no bot credentials were used).
- Delivery is not exactly-once: ambiguous outcomes become `unknown`, so a message can be lost but is never duplicated by a retry.
- "Duplicate events prevented" counts since the backend last started; the database-level guarantee itself is permanent.
- Messages are sent one at a time per chat, which suits Telegram's ~1 message/second per-chat limit. A burst of 20 or more deals is delivered newest-first over several seconds.
- The backend must be running. If the PC sleeps, nothing is sent; when it wakes, deals older than the expiry are dropped.

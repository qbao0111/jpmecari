# HANDOFF — Mercari Hunter (after Phase A.1, 2026-12-03)

## Headline
**Autonomous monitoring is still blocked on a data source.** No free, Mercari-authorized way to get fresh listings every 30 s exists. The only autonomous option is the optional paid third-party **SearchApi.io** provider, implemented but **not verified live** (needs the user's key and acceptance of its cost/terms). Companion mode is assisted *manual* monitoring and is not presented as autonomous.

## Status
| Area | State |
|---|---|
| Watchlists, URL import, VND/JPY price range, presets | done, tested |
| Deterministic matching (NFKC, include/exclude, price, condition, availability) | done, tested |
| Scheduler (budget, coalescing, backoff, Retry-After, pause on block, no catch-up) | done, tested |
| Dedup, baseline, price-drop events, multi-watch merge | done, tested |
| Local alerts (desktop, sound, unread, test alert), SSE | done, tested |
| Feeds + sorts, benchmark presets, CSV, P50/P95 | done, tested |
| Freshness tracking (acquisition, source_fresh, snapshot hash, no_new_snapshot), acquisition banner, stale warning | done, backend tested; UI built (e2e not re-run after this change, by request) |
| Fixture provider | done (synthetic) |
| Companion provider + userscript | done, verified with 15 real cards; **manual** |
| SearchApi provider | done, unit-tested with mocked HTTP; **live unverified** |
| Direct Mercari provider | **blocked** (help 900; private API) |
| Telegram | deferred to Phase C |

## Architecture
`backend/app`: `providers/` (fixture, companion, searchapi, mercari-blocked) → `scheduler/` (groups by query, budget, backoff, freshness) → `services/pipeline.py` (dedup, match, events) → `notifications/` (LocalNotifier → SSE) ; `repositories/` over SQLite migrations `001–003`; `api/routes.py`. `frontend/src`: React pages Monitor / Watchlists / Benchmark / Health / Settings.

## Tests (last runs)
- pytest: 108 passed (incl. 14 SearchApi/freshness tests, all HTTP mocked); ruff + mypy clean.
- vitest: 8 passed. Build OK.
- Playwright e2e: 4 passed before Phase A.1 UI changes; not re-run after them (user asked to skip). A new assertion for the acquisition banner was added to `dashboard.spec.ts`.

## Measured (fixture / companion, local)
Request P50 0.26 ms · processing P50 0.73 ms / P95 1.27 ms · scheduler delay P50 5 ms / P95 7.7 ms · discovery→alert ≈ 1 ms · RSS ≈ 57 MB · 120 cards × 10 watches ≈ 22 ms · real companion batch (15 cards) 0.98 ms. Source freshness and creation→detection for SearchApi: not measured (no key).

## Known limitations
- SearchApi cost scales with each distinct query (30 s ≈ 86 400 req/month/query).
- SearchApi freshness depends on their upstream fetch; unknown until measured.
- Companion search cards have no condition or creation time.

## Next steps
1. User decides on SearchApi: add `MH_SEARCHAPI_KEY` to `.env`, run one watch for a day at 60–120 s, read Benchmark → "fresh snapshot interval" and "creation → discovery".
2. If acceptable, approve Phases A/B → Phase C (Telegram).
3. Re-run Playwright e2e.

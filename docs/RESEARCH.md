# Research: existing implementations, competitors, Mercari policy

Researched 2026-12-03. Pages were read through a fetch tool; repository source trees were
only partially read (README + manifests), so statements about internals are marked where
unverified. No code was copied from any repository.

## 1. Open-source repositories

| Repo | Stack | How it gets Mercari data | State / dedup | Notify | License | Status |
|---|---|---|---|---|---|---|
| nfrederick023/mercari-watches | TypeScript, NestJS 11, Docker | Not stated in README; no browser dependency (axios + jsdom), so likely plain HTTP. Unverified. | `watches.json` file + in-memory request cache | email, web-push, Discord | `UNLICENSED` in package.json → not reusable | 55 commits, active-looking, date not visible |
| Microck/MercariSpy | Python 3.9, Selenium + undetected-chromedriver, BeautifulSoup | Browser automation with an anti-detection driver, CSS-selector scraping | `mercari_known_products.json`, 7-day cleanup | Telegram (photos) | No license | **Archived** 2025-12-29 |
| yksanjo/mercari-agent | TypeScript, Playwright, Anthropic SDK, Telegram | Headless Chromium, DOM scrape of `li[data-testid="item-cell"]` | README claims SQLite WAL (no driver in manifest — unverified) | Telegram/stdout; optional LLM scoring; stubbed auto-buy | MIT | 2 commits, v0.1.0 |
| neotruong/emthao-jp-search | Node/Express + Playwright, React/Vite | Playwright loads `jp.mercari.com/search` and intercepts the private `api.mercari.jp/v2/entities:search` JSON | In-memory 7-min cache | none (planned) | No license | Internal, phase 1 |

### What we took (ideas only)
- **Scheduling** (mercari-watches): in-process polling with a *minimum* interval (30 s) and a
  default well above it (90 s). We adopt the same "requested vs. enforced minimum" split.
- **State** (MercariSpy, mercari-watches): JSON-file state is fragile on crash. We use SQLite
  (WAL) with unique keys instead.
- **Filtering** (mercari-agent): a declarative criteria object (price min/max, exclude words,
  condition). We implement a deterministic engine with documented AND/OR semantics.
- **Normalization** (emthao): keep the canonical JPY price; filter to on-sale items.
- **DOM shape**: `li[data-testid="item-cell"]` is the stable hook used by two repos; we verified
  it ourselves on 2026-12-03 (see DATA_SOURCE_FEASIBILITY.md).

### What we rejected
- Anti-detection drivers (undetected-chromedriver), private API interception, DPoP token
  handling — explicitly out of scope (security-control circumvention / private API reverse
  engineering).
- Server-side headless browser polling — conflicts with Mercari's prohibited-conduct guide (below).
- Automatic purchasing (mercari-agent's auto-buy) — out of scope by requirement.
- JSON-file persistence, Render/Vercel hosting — replaced by local SQLite.

## 2. Competing products

| | NotifyJP | Japan Alerts |
|---|---|---|
| Marketplaces | Mercari (Yahoo exploring) | Mercari, Yahoo Auctions, Rakuma, Yahoo Flea Market |
| Claimed latency | "within a minute" | self-reported medians: Mercari 28 s, Yahoo Flea 11 s |
| Filters | keyword, brand, seller, category, price, BIN/auction, whole-word | keyword EN/JP, price in own currency, ≤100 excludes, condition, hide business sellers, description search |
| Channels | Discord, Telegram, email, browser push | Discord, Telegram, email, push, live feed |
| Price | free beta | $0 (3 searches, 3 h delay) / $19 / $49 per month |
| Data source | not disclosed; "not affiliated with Mercari" | not disclosed; "not affiliated" |

Takeaways: ~30 s median latency is the market benchmark; neither discloses an authorized data
feed. Useful features to copy conceptually: exclude lists, price in local currency (VND),
"hide business sellers" (Mercari Shops items are a separate URL shape `/shops/product/...`).

## 3. Mercari official documentation

- **Help 45 (search / saved searches)**: up to 100 saved search conditions, each with optional
  new-arrival notifications (新着通知) in the official app. The only third-party programmatic
  channel mentioned is a ChatGPT "Apps" integration (search only, account-linked).
- **Help 900 (prohibited conduct)** includes: accessing the service by a method other than the
  interface Mercari provides; using the service/content outside the service for commercial
  purposes without prior written permission; unauthorized access; reverse engineering;
  conduct that burdens servers.
- **ToS (rev. 2025-10-22)** Art. 8 incorporates the prohibited-conduct guide; Art. 5 allows
  account suspension without notice.
- **robots.txt**: `/search` and `/item` are not disallowed for `*` — but robots.txt is not a
  grant of permission and does not override the ToS.
- **No public developer API** for buyer-side search was found (developers.mercari.com does not
  resolve).

## 4. Architectural decisions

1. **Provider abstraction first.** Matching, dedup, scheduler, alerts and dashboard are
   provider-agnostic. Providers: `fixture` (dev/test), `companion` (user's own browser),
   `mercari` (placeholder that reports BLOCKED until an authorized source exists).
2. **No server-side requests to Mercari.** See DATA_SOURCE_FEASIBILITY.md for why.
3. **Companion ingest**: an optional userscript reads listing cards from the Mercari search
   page *the user has opened in their own browser* and posts them to `127.0.0.1`. It makes no
   requests to Mercari and does not auto-refresh. This gives real data for UAT without
   automating Mercari's site.
4. **SQLite + in-process asyncio**, no Redis/Celery. One process, one scheduler, lock file to
   prevent duplicate instances.
5. **Local alerts first** (SSE → browser Notification + WebAudio beep). Telegram is deferred
   (Phase C) behind a `Notifier` interface.

## Phase A.1 addendum (2026-12-03)
- Mercari help 239: saved-search notifications = email / app push (phone only) / LINE; no web or PC delivery, not near-real-time except phone push.
- `mercari-watches` and similar repos use the private `api.mercari.jp/v2/entities:search` with generated DPoP JWTs → excluded (reverse engineering, no license).
- Browser auto-refresh: cannot be verified as permitted under help 900 → not built.
- SearchApi.io offers a documented `mercari_jp_search` engine with `created_at`; third-party, paid, not Mercari-authorized. Built as opt-in `searchapi` provider. See DATA_SOURCE_FEASIBILITY.md § Phase A.1.

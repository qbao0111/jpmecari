# Phase 0 — Data source feasibility (Mercari Japan)

**Verdict: automated live polling of Mercari Japan is BLOCKED.** No documented, authorized
source for buyer-side search data was found, and Mercari's prohibited-conduct guide forbids
accessing the service by methods other than its provided interface. The application ships
with a fixture provider (engineering tests) and an opt-in **browser companion** that ingests
what the user's own browser displays. Neither of these is "automated 30-second monitoring".

## 1. Candidate sources evaluated

| Source | Documented? | Authorized for automated use? | Freshness | Notes |
|---|---|---|---|---|
| Public developer API | No — none exists for Mercari JP buyer search | — | — | developers.mercari.com does not resolve |
| `api.mercari.jp/v2/entities:search` (what the website calls) | No (private) | No — requires DPoP-signed requests; using it = private API reverse engineering | real-time | **Excluded by requirement** |
| Server-side HTTP GET of `jp.mercari.com/search` | Public page | Not authorized (help 900: non-provided access method) | — | **Technically useless anyway**: verified the server HTML contains 0 `item-cell` elements; results are rendered client-side |
| Server-side headless browser (Playwright/Selenium) | — | Not authorized (same clause); also "automation of the provided interface" | real-time | Approach of MercariSpy / mercari-agent / emthao. Rejected. |
| Official saved-search 新着通知 (app push) | Yes (help 45) | Yes — it is Mercari's own feature | Mercari-controlled, unmeasured | Push notifications inside the Mercari app; no export/webhook. Recommended as the user's comparison baseline |
| ChatGPT Apps integration | Yes (help 45) | Only through ChatGPT, account-linked | unknown | Not a programmatic feed for a local app |
| Licensed third-party data provider | none found publicly | — | — | NotifyJP / Japan Alerts do not disclose sources or sell feeds |
| **User's own browser page (companion userscript)** | Public page viewed normally | The user views Mercari through Mercari's interface; the script only reads the rendered DOM and adds **zero** requests | as fresh as the user's last refresh | Implemented, opt-in, experimental |

## 2. Bounded live smoke test (performed 2026-12-03)

Scope: **one** page view of
`https://jp.mercari.com/search?keyword=デジカメ&status=on_sale&sort=created_time&order=desc`
in a normal (non-stealth) browser, plus **one** re-fetch of that same URL from inside the page
to inspect the server HTML. No login, no API calls, no repetition.

Observed:
- 120 `li[data-testid="item-cell"]` cards rendered client-side. Inner hooks:
  `a[data-testid="thumbnail-link"]` (href `/item/m<digits>` or `/shops/product/<id>`),
  `[data-testid="item-tile-price"]`, `[data-testid="thumbnail-item-name"]`, `img` (thumbnail on
  `static.mercdn.net/thumb/item/webp/<id>_1.jpg`).
- Server HTML: 388 kB, **0** item cells, no `__NEXT_DATA__` → no listing data without running
  the site's JavaScript (which calls the private API).
- **Prices were shown in VND**, not JPY, because the visitor's `country_code` cookie was `VN`.
  The card does not expose the underlying JPY amount. The companion therefore records the
  displayed currency and amount; `price_jpy` is set only when the card shows `¥`. If the
  display currency is VND, the app can *estimate* JPY with the user's configured rate and marks
  the value `estimated` everywhere.
- Cards contain **no condition, no creation timestamp, no seller**. These fields stay `null`
  (never fabricated). Listing creation-to-discovery latency cannot be measured.
- Newest-first (`sort=created_time&order=desc`) results include loosely related items (plants,
  lighters) because Mercari matches descriptions too → local include/exclude title filtering
  is valuable.
- Sold status: on-sale filter in the URL; cards carry no machine-readable sold flag in this
  sample.

## 3. Polling interval

- No authorized provider exists, so **no polling interval is permitted** for automated access.
  The `mercari` provider reports `BLOCKED` and the scheduler never calls it.
- Fixture provider: minimum interval 5 s (tests), default 30 s.
- Companion: no polling at all. Effective interval = the user's own refresh cadence; the app
  measures and displays it.
- Japan Alerts self-reports a 28 s median for Mercari, i.e. 30 s is the competitive target if an
  authorized source becomes available.

## 4. What would unblock live monitoring

1. Written permission from Mercari (help 900 explicitly allows commercial use *with prior
   written permission*) or a partner/data API.
2. A licensed data vendor offering a documented feed with stated rate limits.
3. Implement `MercariProvider.fetch()` against that source — the interface, scheduler,
   rate-limit and backoff handling already exist (`backend/app/providers/base.py`).

## 5. Risks of the companion mode (user should read)

- It depends on Mercari's DOM; selectors can break silently (the app shows a stale-data warning
  when no companion batch arrived recently and logs parse failures).
- It is only as fresh as the user's manual refreshes; it does not detect anything while the tab
  is not refreshed.
- Using browser extensions/userscripts on Mercari is the user's own decision; the script does
  not auto-refresh or send requests to Mercari, by design. Do not modify it to auto-reload the
  page: that would be automated access.

---

# Phase A.1 — Autonomous monitoring blocker (2026-12-03)

Goal: fresh Mercari data every ~30 s **without the user touching Mercari**. Companion mode does not meet this (it needs the user to reload the page).

| Option | Autonomous? | Permitted? | 30 s? | Verdict |
|---|---|---|---|---|
| Mercari saved-search alerts (help 239) | yes | yes (official) | **no** — email 1–2×/day or every 3 days, LINE daily, real-time push only to the phone app | Not a source the app can read; useful only as a phone backup |
| Mercari official public API | — | — | — | Does not exist for buyers |
| Direct requests to jp.mercari.com / api.mercari.jp | yes | **no** — help 900 forbids access by means other than Mercari's interface; private API needs DPoP-signed tokens | — | Excluded |
| Open-source repos (e.g. `mercari-watches`, `mercari` PyPI) | yes | **no** — they forge DPoP JWTs against the private API; no license | — | Excluded (private-API reverse engineering) |
| Browser auto-refresh (extension / userscript reloading the page) | yes | **not verifiable as permitted** — automated access ≠ "Mercari's interface"; no written permission | — | **Not implemented.** Companion never auto-refreshes |
| **SearchApi.io `mercari_jp_search`** | yes | Documented commercial API. **Not affiliated with or authorized by Mercari**; their ToS makes the customer responsible / indemnify them | yes (needs ≥ BigData plan for 30 s) | **Only viable autonomous option.** Implemented as opt-in provider `searchapi` |

## SearchApi details
- `GET https://www.searchapi.io/api/v1/search?engine=mercari_jp_search&q=…&sort_by=newest` (key sent as `Authorization: Bearer`, never in URL/logs).
- Results include `item_id, title, link, extracted_price, condition, status, thumbnail, created_at` → real **listing → detection latency** can be measured.
- Errors: 400/401/429/500/503; failed requests are not billed. Hourly cap ≈ 20 % of monthly plan credits.
- Pricing (12/2026): Developer $40/10k, Production $100/35k, BigData $250/100k requests/month; 100 free trial requests.
- Volume per search query: 30 s ≈ 86 400/month (BigData), 60 s ≈ 43 200 (BigData), 120 s ≈ 21 600 (Production). Each extra distinct query multiplies this.
- Freshness depends on SearchApi's own fetch (seconds-level per their docs) — **not verified live**: no key was available in this phase.

## Freshness semantics now enforced by the app
- Each scan records `acquisition` (autonomous / manual / synthetic), `source_fresh`, `snapshot_hash`, `newest_created_at`.
- A companion batch identical to the previous snapshot is stored as `no_new_snapshot` and is **not** counted as a marketplace scan.
- "Last successful scan" = last scan with fresh source data. Dashboard banner states whether data is autonomous, whether a human is required, the last fresh snapshot time, and warns when fresh data stops (age > max(stale_after, 3 × interval)).

## Conclusion
**No free, Mercari-authorized autonomous source exists.** Autonomous monitoring is possible only via the paid third-party SearchApi, at the user's own cost and legal risk, and is unverified until the user adds a key. Without it the MVP is *assisted manual* monitoring (companion) — not autonomous.

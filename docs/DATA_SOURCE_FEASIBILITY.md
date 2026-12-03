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

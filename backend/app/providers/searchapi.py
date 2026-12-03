"""SearchApi.io "Mercari JP Search" provider — autonomous, paid, third-party.

Documented API: GET https://www.searchapi.io/api/v1/search?engine=mercari_jp_search
(see docs/DATA_SOURCE_FEASIBILITY.md §6). SearchApi is NOT affiliated with or authorized by
Mercari; it collects public search pages itself. Using it is the user's decision (cost + terms).

- The API key comes only from MH_SEARCHAPI_KEY (.env); it is sent as a Bearer header, never in
  the URL, never logged, never returned to the dashboard.
- Without a key the provider reports BLOCKED and the scheduler never calls it.
- 401/403 → AccessBlocked (pauses), 429 → RateLimited (Retry-After if present),
  5xx/503/network → transient backoff, timeouts → ProviderTimeout.
- Health checks never spend credits (no network call).
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.models.schemas import CONDITION_CODES, Listing, SearchQuery
from app.providers.base import (
    AccessBlocked,
    FetchResult,
    Provider,
    ProviderCapabilities,
    ProviderHealth,
    ProviderMode,
    ProviderTimeout,
    RateLimited,
    TransientProviderError,
    parse_retry_after,
)

ENDPOINT = "https://www.searchapi.io/api/v1/search"
THUMB_HOSTS = {"static.mercdn.net", "assets.mercari-shops-static.com"}
_STATUS = {"on_sale": "on_sale", "trading": "trading", "sold_out": "sold"}
NOT_CONFIGURED = "Chưa cấu hình MH_SEARCHAPI_KEY trong .env — nguồn tự động SearchApi chưa bật."


def _iso_utc(s: Any) -> str | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None  # ambiguous: do not guess
    from app.clock import iso

    return iso(dt)


def normalize_item(item: dict[str, Any]) -> Listing | None:
    item_id = str(item.get("item_id") or "").strip()
    title = " ".join(str(item.get("title") or "").split())
    if not item_id or not title:
        return None
    link = str(item.get("link") or "")
    try:
        parts = urlsplit(link)
        host_ok = parts.scheme == "https" and parts.hostname == "jp.mercari.com"
    except ValueError:
        host_ok = False
    is_shop = bool(item.get("shop")) or "/shops/product/" in link
    marketplace = "mercari_shops" if is_shop else "mercari"
    if not host_ok:
        link = (
            f"https://jp.mercari.com/shops/product/{item_id}" if is_shop else f"https://jp.mercari.com/item/{item_id}"
        )
    price = item.get("extracted_price")
    currency = str(item.get("currency") or "JPY").upper()
    price_jpy = int(price) if isinstance(price, int | float) and currency == "JPY" else None
    cond = item.get("condition_id")
    condition = CONDITION_CODES.get(int(cond)) if isinstance(cond, int | str) and str(cond).isdigit() else None
    thumb = item.get("thumbnail")
    try:
        if not (isinstance(thumb, str) and urlsplit(thumb).scheme == "https" and urlsplit(thumb).hostname in THUMB_HOSTS):
            thumb = None
    except ValueError:
        thumb = None
    return Listing(
        marketplace=marketplace,
        listing_id=item_id,
        title=title,
        price_jpy=price_jpy,
        display_price=int(price) if isinstance(price, int | float) else None,
        display_currency=currency if isinstance(price, int | float) else None,
        condition=condition,  # type: ignore[arg-type]
        status=_STATUS.get(str(item.get("status") or ""), "unknown"),  # type: ignore[arg-type]
        thumbnail_url=thumb,
        url=link,
        created_at_source=_iso_utc(item.get("created_at")),
    )


class SearchApiProvider(Provider):
    name = "searchapi"

    def __init__(
        self,
        api_key: str | None,
        max_requests_per_hour: int = 120,
        min_interval_s: int = 30,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key or None
        self.max_requests_per_hour = max_requests_per_hour
        self.min_interval_s = min_interval_s
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self.requests_made = 0  # billable attempts this process (200 responses are billed)

    @property
    def configured(self) -> bool:
        return self.api_key is not None

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=self.name,
            mode=ProviderMode.LIVE if self.configured else ProviderMode.BLOCKED,
            label="SearchApi.io (tự động, trả phí, bên thứ ba)",
            supports_polling=True,
            newest_first=True,
            min_interval_s=self.min_interval_s,
            max_requests_per_hour=self.max_requests_per_hour,
            fields=["title", "price_jpy", "condition", "status", "thumbnail", "url", "created_at"],
            creation_timestamp=True,
            description=(
                "API bên thứ ba có tài liệu (searchapi.io). Không liên kết/được Mercari ủy quyền. "
                "Mỗi lần quét = 1 request tính phí. " + ("" if self.configured else NOT_CONFIGURED)
            ),
            acquisition="autonomous",
            requires_human_interaction=False,
        )

    async def health(self) -> ProviderHealth:
        if not self.configured:
            return ProviderHealth(ok=False, status="not_configured", detail=NOT_CONFIGURED)
        return ProviderHealth(ok=True, status="configured", detail="key present (not validated until first scan)")

    def build_params(self, q: SearchQuery) -> dict[str, str]:
        p: dict[str, str] = {"engine": "mercari_jp_search", "sort_by": "newest", "page": "1"}
        if q.keyword:
            p["q"] = q.keyword[:500]
        if q.status == "on_sale":
            p["item_status"] = "on_sale"
        if q.condition_ids:
            p["condition"] = ",".join(CONDITION_CODES[c] for c in q.condition_ids)
        if q.price_min:
            p["price_min"] = str(min(max(q.price_min, 1), 9_999_999))
        if q.price_max:
            p["price_max"] = str(min(max(q.price_max, 1), 9_999_999))
        if q.category_id:
            p["category_id"] = q.category_id
        if q.brand_id and q.brand_id.isdigit():
            p["brand_id"] = q.brand_id
        return p

    async def fetch(self, query: SearchQuery) -> FetchResult:
        if not self.configured:
            raise AccessBlocked(NOT_CONFIGURED)
        if not query.keyword and not query.category_id and not query.brand_id:
            raise AccessBlocked("SearchApi cần từ khóa, category_id hoặc brand_id")
        if self._client is None:
            self._client = httpx.AsyncClient(transport=self._transport, timeout=httpx.Timeout(30.0))
        t0 = time.perf_counter()
        self.requests_made += 1
        try:
            r = await self._client.get(
                ENDPOINT, params=self.build_params(query), headers={"Authorization": f"Bearer {self.api_key}"}
            )
        except httpx.TimeoutException as e:
            raise ProviderTimeout("SearchApi timeout") from e
        except httpx.HTTPError as e:
            raise TransientProviderError(f"network error: {type(e).__name__}") from e
        ms = (time.perf_counter() - t0) * 1000
        if r.status_code in (401, 403):
            raise AccessBlocked(f"SearchApi từ chối API key (HTTP {r.status_code})", r.status_code)
        if r.status_code == 429:
            raise RateLimited(parse_retry_after(r.headers.get("retry-after")), 429)
        if r.status_code >= 500:
            raise TransientProviderError(f"SearchApi HTTP {r.status_code}", r.status_code)
        if r.status_code != 200:
            raise TransientProviderError(f"SearchApi HTTP {r.status_code}: {r.text[:200]}", r.status_code)
        try:
            data = r.json()
        except ValueError as e:
            raise TransientProviderError("invalid JSON from SearchApi", r.status_code) from e
        items = data.get("organic_results") or []
        listings = [li for li in (normalize_item(i) for i in items if isinstance(i, dict)) if li]
        notes = []
        if data.get("error") and not items:
            notes.append(f"provider: {str(data['error'])[:200]}")
        meta = data.get("search_metadata") or {}
        if meta.get("total_time_taken") is not None:
            notes.append(f"provider_total_time_s={meta.get('total_time_taken')}")
        return FetchResult(listings=listings, http_status=200, request_ms=ms, notes=notes)

    async def aclose(self) -> None:
        if self._client:
            await self._client.aclose()

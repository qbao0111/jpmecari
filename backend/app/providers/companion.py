"""Browser-companion provider: listings captured from the Mercari search page that the USER has
open in their own browser, posted to 127.0.0.1 by a userscript. The server never contacts
Mercari; this provider is not polled. Freshness = the user's own page refreshes.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from app.models.schemas import Listing, SearchQuery
from app.providers.base import (
    FetchResult,
    Provider,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    ProviderMode,
)

THUMB_HOSTS = {"static.mercdn.net", "assets.mercari-shops-static.com"}
_ITEM_RE = re.compile(r"^/item/(m\d{5,20})/?$")
_SHOP_RE = re.compile(r"^/shops/product/([A-Za-z0-9]{8,40})/?$")
_CURRENCY_RE = re.compile(r"(¥|￥|円|JPY|[A-Z]{3})")


class CompanionCard(BaseModel):
    href: str = Field(max_length=500)
    title: str = Field(default="", max_length=500)
    price_text: str = Field(default="", max_length=100)
    thumbnail: str | None = Field(default=None, max_length=1000)
    sold: bool = False


class CompanionBatch(BaseModel):
    search_url: str = Field(max_length=2048)
    captured_at: str | None = Field(default=None, max_length=40)
    cards: list[CompanionCard] = Field(max_length=300)


def parse_price(text: str) -> tuple[int | None, str | None]:
    """'VND\\n51,810' → (51810, 'VND'); '¥3,000' → (3000, 'JPY'). Unknown → (None, None)."""
    t = text.replace("\n", " ").strip()
    digits = re.sub(r"[^\d]", "", t)
    if not digits or len(digits) > 12:
        return None, None
    m = _CURRENCY_RE.search(t)
    cur = None
    if m:
        cur = "JPY" if m.group(1) in ("¥", "￥", "円", "JPY") else m.group(1)
    return int(digits), cur


def normalize_card(
    card: CompanionCard, vnd_per_jpy: float | None, on_sale_filter: bool
) -> Listing | None:
    try:
        parts = urlsplit(card.href)
    except ValueError:
        return None
    if parts.netloc and parts.netloc.lower() != "jp.mercari.com":
        return None
    path = parts.path
    if m := _ITEM_RE.match(path):
        marketplace, lid = "mercari", m.group(1)
        url = f"https://jp.mercari.com/item/{lid}"
    elif m := _SHOP_RE.match(path):
        marketplace, lid = "mercari_shops", m.group(1)
        url = f"https://jp.mercari.com/shops/product/{lid}"
    else:
        return None

    title = " ".join(card.title.split()).removesuffix("のサムネイル").strip()
    if not title:
        return None

    amount, cur = parse_price(card.price_text)
    price_jpy: int | None = None
    estimated = False
    if amount is not None and cur == "JPY":
        price_jpy = amount
    elif amount is not None and cur == "VND" and vnd_per_jpy and vnd_per_jpy > 0:
        price_jpy = round(amount / vnd_per_jpy)
        estimated = True

    thumb = None
    if card.thumbnail:
        try:
            tp = urlsplit(card.thumbnail)
            if tp.scheme == "https" and (tp.hostname or "") in THUMB_HOSTS:
                thumb = card.thumbnail
        except ValueError:
            thumb = None

    if card.sold:
        status = "sold"
    elif on_sale_filter:
        status = "on_sale"  # the page itself was filtered to 販売中のみ
    else:
        status = "unknown"

    return Listing(
        marketplace=marketplace,
        listing_id=lid,
        title=title,
        price_jpy=price_jpy,
        price_is_estimated=estimated,
        display_price=amount,
        display_currency=cur,
        condition=None,  # not shown on search cards
        status=status,  # type: ignore[arg-type]
        thumbnail_url=thumb,
        url=url,
        created_at_source=None,  # not shown on search cards
    )


class CompanionProvider(Provider):
    name = "companion"

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=self.name,
            mode=ProviderMode.COMPANION,
            label="Trình duyệt của bạn (companion)",
            supports_polling=False,
            newest_first=True,
            min_interval_s=0,
            max_requests_per_hour=0,
            fields=["title", "price (display currency)", "thumbnail", "url"],
            creation_timestamp=False,
            description=(
                "Đọc kết quả từ trang tìm kiếm Mercari bạn tự mở trong trình duyệt (userscript). "
                "Ứng dụng không gửi request nào tới Mercari. Dữ liệu mới chỉ khi bạn tải lại trang."
            ),
            acquisition="manual",
            requires_human_interaction=True,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, status="ok", detail="waiting for browser batches")

    async def fetch(self, query: SearchQuery) -> FetchResult:
        raise ProviderError("companion provider is push-only")

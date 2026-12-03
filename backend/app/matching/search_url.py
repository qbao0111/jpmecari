"""Parse a pasted Mercari Japan search URL into a SearchQuery. Never fetches the URL.

SSRF defence: only https://jp.mercari.com/(<lang>/)search is accepted; userinfo, ports,
IP literals, other hosts and schemes are rejected. The URL is used only as text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

from app.models.schemas import MAX_PRICE, SearchQuery

ALLOWED_HOSTS = {"jp.mercari.com"}
_PATH_RE = re.compile(r"^/(?:[a-z]{2}(?:-[A-Za-z]{2,4})?/)?search/?$")
_IGNORED = {"sort", "order", "page_token", "t1_", "search_condition_id", "afid"}
_KNOWN = {
    "keyword",
    "exclude_keyword",
    "price_min",
    "price_max",
    "item_condition_id",
    "status",
    "category_id",
    "brand_id",
}


class SearchUrlError(ValueError):
    pass


@dataclass
class ParsedSearch:
    query: SearchQuery
    recognized: dict[str, str] = field(default_factory=dict)
    ignored: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


def validate_mercari_url(url: str) -> None:
    if not isinstance(url, str) or len(url) > 2048:
        raise SearchUrlError("URL quá dài hoặc không hợp lệ")
    if any(c in url for c in "\r\n\t\\"):
        raise SearchUrlError("URL chứa ký tự không hợp lệ")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as e:
        raise SearchUrlError("URL không hợp lệ") from e
    if parts.scheme != "https":
        raise SearchUrlError("Chỉ chấp nhận https://")
    if parts.username or parts.password or "@" in parts.netloc:
        raise SearchUrlError("URL không được chứa thông tin đăng nhập")
    if port not in (None, 443):
        raise SearchUrlError("Không chấp nhận cổng tùy chỉnh")
    host = (parts.hostname or "").lower().rstrip(".")
    if host not in ALLOWED_HOSTS:
        raise SearchUrlError("Chỉ chấp nhận URL tìm kiếm của jp.mercari.com")
    if not _PATH_RE.match(parts.path):
        raise SearchUrlError("Đường dẫn phải là trang tìm kiếm /search")


def _int(v: str, name: str) -> int:
    v = v.strip()
    if not v.isdigit() or len(v) > 9:
        raise SearchUrlError(f"{name} không phải số nguyên hợp lệ")
    n = int(v)
    if n > MAX_PRICE:
        raise SearchUrlError(f"{name} quá lớn")
    return n


def parse_search_url(url: str) -> ParsedSearch:
    validate_mercari_url(url)
    qs = parse_qs(urlsplit(url.strip()).query, keep_blank_values=False)
    first = {k: v[0] for k, v in qs.items() if v}
    recognized: dict[str, str] = {}
    data: dict[str, object] = {}

    if "keyword" in first:
        data["keyword"] = first["keyword"]
    if "exclude_keyword" in first:
        data["exclude_keyword"] = first["exclude_keyword"]
    if "price_min" in first:
        data["price_min"] = _int(first["price_min"], "price_min")
    if "price_max" in first:
        data["price_max"] = _int(first["price_max"], "price_max")
    if "item_condition_id" in first:
        ids = []
        for part in first["item_condition_id"].split(","):
            part = part.strip()
            if part:
                ids.append(_int(part, "item_condition_id"))
        data["condition_ids"] = ids
    status = first.get("status", "")
    # Mercari uses status=on_sale for "販売中のみ"; anything else means all.
    data["status"] = "on_sale" if "on_sale" in status.split(",") else "all"
    if "category_id" in first:
        data["category_id"] = first["category_id"][:200]
    if "brand_id" in first:
        data["brand_id"] = first["brand_id"][:200]

    try:
        query = SearchQuery(**data)  # type: ignore[arg-type]
    except ValueError as e:
        raise SearchUrlError(f"Tham số không hợp lệ: {e}") from e

    for k in _KNOWN:
        if k in first:
            recognized[k] = first[k]
    ignored = sorted(k for k in first if k in _IGNORED)
    unsupported = sorted(k for k in first if k not in _KNOWN and k not in _IGNORED)
    if query.price_min is not None and query.price_max is not None and query.price_min > query.price_max:
        raise SearchUrlError("price_min lớn hơn price_max")
    return ParsedSearch(query=query, recognized=recognized, ignored=ignored, unsupported=unsupported)


def build_search_url(q: SearchQuery) -> str:
    """Canonical newest-first Mercari search URL for the 'Open original search' button."""
    params: dict[str, str] = {}
    if q.keyword:
        params["keyword"] = q.keyword
    if q.exclude_keyword:
        params["exclude_keyword"] = q.exclude_keyword
    if q.price_min is not None:
        params["price_min"] = str(q.price_min)
    if q.price_max is not None:
        params["price_max"] = str(q.price_max)
    if q.condition_ids:
        params["item_condition_id"] = ",".join(str(c) for c in q.condition_ids)
    if q.status == "on_sale":
        params["status"] = "on_sale"
    if q.category_id:
        params["category_id"] = q.category_id
    if q.brand_id:
        params["brand_id"] = q.brand_id
    params["sort"] = "created_time"
    params["order"] = "desc"
    return "https://jp.mercari.com/search?" + urlencode(params)

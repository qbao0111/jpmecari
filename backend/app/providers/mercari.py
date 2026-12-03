"""Placeholder for an AUTHORIZED Mercari data source.

No authorized source exists today (see docs/DATA_SOURCE_FEASIBILITY.md), so this provider
reports BLOCKED and refuses to fetch. When a permitted feed is available (written permission or
a licensed vendor), implement `fetch()` with httpx: set a timeout, map 429 + Retry-After to
RateLimited, 401/403/CAPTCHA pages to AccessBlocked, 5xx/network errors to
TransientProviderError, and set `min_interval_s` / `max_requests_per_hour` to the permitted
values. The scheduler, matching and alerting need no changes.
"""

from __future__ import annotations

from app.models.schemas import SearchQuery
from app.providers.base import (
    AccessBlocked,
    FetchResult,
    Provider,
    ProviderCapabilities,
    ProviderHealth,
    ProviderMode,
)

BLOCKED_REASON = (
    "Không có nguồn dữ liệu Mercari được phép truy cập tự động. "
    "Mercari cấm truy cập bằng phương thức ngoài giao diện họ cung cấp (help 900)."
)


class MercariProvider(Provider):
    name = "mercari"

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=self.name,
            mode=ProviderMode.BLOCKED,
            label="Mercari (tự động) — BỊ CHẶN",
            supports_polling=True,
            newest_first=True,
            min_interval_s=30,
            max_requests_per_hour=0,
            fields=[],
            creation_timestamp=False,
            description=BLOCKED_REASON,
            acquisition="none",
            requires_human_interaction=False,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=False, status="blocked", detail=BLOCKED_REASON)

    async def fetch(self, query: SearchQuery) -> FetchResult:
        raise AccessBlocked(BLOCKED_REASON)

"""Deterministic fixture provider. Data is fake and flagged is_fixture everywhere.

Simulation: every fetch "publishes" one more catalog item (newest first), and one item drops
its price at fetch #6, so the dashboard and alerts can be exercised without network access.
Test hooks: `fail_next` (exceptions to raise) and `delay_s` (simulated latency).
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from app.matching.normalize import normalize_text
from app.models.schemas import Listing, SearchQuery
from app.providers.base import (
    FetchResult,
    Provider,
    ProviderCapabilities,
    ProviderHealth,
    ProviderMode,
)

DEFAULT_FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "listings.json"


class FixtureProvider(Provider):
    name = "fixture"

    def __init__(
        self,
        path: Path | None = None,
        simulate: bool = True,
        initial_visible: int = 12,
        page_size: int = 30,
        min_interval_s: int = 5,
    ) -> None:
        raw = json.loads((path or DEFAULT_FIXTURE).read_text(encoding="utf-8"))
        self.catalog: list[dict[str, object]] = raw["listings"]
        self.price_drops: list[dict[str, object]] = raw.get("price_drops", [])
        self.simulate = simulate
        self.initial_visible = initial_visible
        self.page_size = page_size
        self.min_interval_s = min_interval_s
        self.fetch_count = 0
        self.fail_next: list[Exception] = []
        self.delay_s = 0.0

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name=self.name,
            mode=ProviderMode.FIXTURE,
            label="Dữ liệu mẫu (FIXTURE)",
            supports_polling=True,
            newest_first=True,
            min_interval_s=self.min_interval_s,
            max_requests_per_hour=None,
            fields=["title", "price_jpy", "condition", "status"],
            creation_timestamp=False,
            description="Dữ liệu giả lập để kiểm thử. KHÔNG phải dữ liệu thật từ Mercari.",
            acquisition="synthetic",
            requires_human_interaction=False,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, status="ok", detail="fixture data")

    def _visible(self) -> list[dict[str, object]]:
        n = len(self.catalog)
        if self.simulate:
            n = min(n, self.initial_visible + self.fetch_count - 1)
        return self.catalog[:n]

    async def fetch(self, query: SearchQuery) -> FetchResult:
        t0 = time.perf_counter()
        self.fetch_count += 1
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.fail_next:
            raise self.fail_next.pop(0)

        prices = {}
        for d in self.price_drops:
            if self.fetch_count >= int(d["at_fetch"]):  # type: ignore[call-overload]
                prices[d["id"]] = d["price"]

        kw_tokens = [t for t in normalize_text(query.keyword).split() if t]
        items = []
        for raw in reversed(self._visible()):  # newest (last published) first
            hay = normalize_text(f"{raw['title']} {' '.join(raw.get('tags', []))}")  # type: ignore[arg-type]
            if kw_tokens and not any(t in hay for t in kw_tokens):
                continue
            price = int(prices.get(raw["id"], raw["price"]))  # type: ignore[call-overload]
            if query.price_min is not None and price < query.price_min:
                continue
            if query.price_max is not None and price > query.price_max:
                continue
            status = str(raw.get("status", "on_sale"))
            if query.status == "on_sale" and status != "on_sale":
                continue
            items.append(
                Listing(
                    marketplace="fixture",
                    listing_id=str(raw["id"]),
                    title=str(raw["title"]),
                    price_jpy=price,
                    condition=raw.get("condition"),  # type: ignore[arg-type]
                    status=status,  # type: ignore[arg-type]
                    thumbnail_url=None,
                    url=None,
                    is_fixture=True,
                )
            )
            if len(items) >= self.page_size:
                break
        return FetchResult(
            listings=items,
            http_status=None,
            request_ms=(time.perf_counter() - t0) * 1000,
            notes=["fixture"],
        )

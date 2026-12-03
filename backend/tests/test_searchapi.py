"""SearchApi provider + freshness semantics. All HTTP is mocked (no live requests)."""

import httpx
import pytest

from app.models.schemas import SearchQuery
from app.providers.base import AccessBlocked, ProviderMode, ProviderTimeout, RateLimited, TransientProviderError
from app.providers.searchapi import SearchApiProvider, normalize_item
from app.services.metrics import compute_metrics
from tests.conftest import Env


def item(i: int, price: int = 5000, created: str = "2026-01-01T00:00:00Z", **kw):  # type: ignore[no-untyped-def]
    d = {
        "item_id": f"m{10000000000 + i}",
        "title": f"Canon IXY {i} デジカメ",
        "link": f"https://jp.mercari.com/item/m{10000000000 + i}",
        "status": "on_sale",
        "price": f"¥{price:,}",
        "extracted_price": price,
        "currency": "JPY",
        "condition_id": 3,
        "thumbnail": f"https://static.mercdn.net/thumb/item/webp/m{10000000000 + i}_1.jpg",
        "created_at": created,
    }
    d.update(kw)
    return d


class FakeApi:
    """Mock SearchApi: returns `self.items` newest-first; records requests."""

    def __init__(self) -> None:
        self.items: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.next_status: list[tuple[int, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.next_status:
            code, headers = self.next_status.pop(0)
            return httpx.Response(code, headers=headers, json={"error": "x"})
        return httpx.Response(200, json={"search_metadata": {"total_time_taken": 1.2}, "organic_results": list(self.items)})

    def provider(self, key: str | None = "test-key-123456") -> SearchApiProvider:
        return SearchApiProvider(key, transport=httpx.MockTransport(self.handler))


def test_normalize_item_maps_fields_and_keeps_creation_time() -> None:
    li = normalize_item(item(1, 4800, status="sold_out", condition_id=2))
    assert li and li.listing_id == "m10000000001" and li.price_jpy == 4800 and li.display_currency == "JPY"
    assert li.status == "sold" and li.condition == "like_new"
    assert li.created_at_source == "2026-01-01T00:00:00.000Z"
    assert li.url == "https://jp.mercari.com/item/m10000000001"


def test_normalize_rejects_unsafe_links_and_thumbs() -> None:
    li = normalize_item(item(2, link="https://evil.example/x", thumbnail="https://evil.example/t.jpg", created_at="2026-01-01T00:00:00"))
    assert li and li.url == "https://jp.mercari.com/item/m10000000002" and li.thumbnail_url is None
    assert li.created_at_source is None  # naive timestamp: not guessed
    assert normalize_item({"item_id": "", "title": "x"}) is None


async def test_request_params_and_key_in_header_not_url() -> None:
    api = FakeApi()
    p = api.provider()
    q = SearchQuery(keyword="デジカメ", price_min=0, price_max=20_000_000, condition_ids=[2, 3], category_id="843")
    await p.fetch(q)
    req = api.requests[0]
    assert req.url.host == "www.searchapi.io"
    params = dict(req.url.params)
    assert params["engine"] == "mercari_jp_search" and params["sort_by"] == "newest"
    assert params["item_status"] == "on_sale" and params["condition"] == "like_new,good"
    assert params["price_max"] == "9999999" and "price_min" not in params and params["category_id"] == "843"
    assert "test-key-123456" not in str(req.url)
    assert req.headers["authorization"] == "Bearer test-key-123456"


@pytest.mark.parametrize(
    ("code", "headers", "exc"),
    [(401, {}, AccessBlocked), (403, {}, AccessBlocked), (429, {"Retry-After": "90"}, RateLimited),
     (503, {}, TransientProviderError), (500, {}, TransientProviderError)],
)
async def test_http_errors_map_to_typed_errors(code: int, headers: dict, exc: type) -> None:
    api = FakeApi()
    api.next_status = [(code, headers)]
    with pytest.raises(exc) as ei:
        await api.provider().fetch(SearchQuery(keyword="IXY"))
    if code == 429:
        assert ei.value.retry_after_s == 90  # type: ignore[attr-defined]


async def test_timeout_maps_to_provider_timeout() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    p = SearchApiProvider("k-123456", transport=httpx.MockTransport(boom))
    with pytest.raises(ProviderTimeout):
        await p.fetch(SearchQuery(keyword="IXY"))


async def test_without_key_provider_is_blocked_and_never_called(env: Env) -> None:
    api = FakeApi()
    env.providers["searchapi"] = api.provider(key=None)
    env.scheduler._sems["searchapi"] = __import__("asyncio").Semaphore(1)
    assert env.providers["searchapi"].capabilities().mode == ProviderMode.BLOCKED
    env.watch(provider="searchapi", query=SearchQuery(keyword="IXY"))
    env.scheduler.set_monitoring(True)
    await env.scheduler.tick()
    await env.scheduler.wait_idle()
    assert api.requests == []


def _use_api(env: Env, api: FakeApi) -> None:
    import asyncio

    env.providers["searchapi"] = api.provider()
    env.scheduler._sems["searchapi"] = asyncio.Semaphore(1)


async def run_tick(env: Env) -> None:
    await env.scheduler.tick()
    await env.scheduler.wait_idle()


async def test_autonomous_monitoring_end_to_end_without_human(env: Env) -> None:
    """User starts monitoring and touches nothing: new listings at the source become alerts."""
    api = FakeApi()
    _use_api(env, api)
    api.items = [item(1), item(2)]
    env.watch(provider="searchapi", query=SearchQuery(keyword="デジカメ"), max_price=10000, requested_interval_s=30)
    q = env.bus.subscribe()
    env.scheduler.set_monitoring(True)
    await run_tick(env)  # baseline
    # A seller lists a new item 12 s before our next scan.
    created = env.clock.now().replace(microsecond=0)
    env.clock.advance(18)
    api.items = [item(3, 6000, created=created.isoformat().replace("+00:00", "Z")), *api.items]
    env.clock.advance(12)
    await run_tick(env)
    alerts = []
    while not q.empty():
        m = q.get_nowait()
        if m.startswith("event: alert"):
            alerts.append(m)
    assert len(alerts) == 1 and "m10000000003" in alerts[0]
    rows = env.db.query("SELECT acquisition, source_fresh, outcome FROM scans ORDER BY id")
    assert [tuple(r) for r in rows] == [("autonomous", 1, "ok"), ("autonomous", 1, "ok")]
    acq = env.scheduler.status()["acquisition"]
    assert acq["autonomous_configured"] and acq["autonomous_receiving"] and not acq["requires_human_interaction"]
    m = compute_metrics(env.db, env.clock, 1)
    assert m["autonomous_scans_ok"] == 2 and m["creation_to_discovery_s"]["p50"] == 30.0
    assert m["fresh_snapshot_interval_s"]["p50"] == 30.0


async def test_autonomous_stale_warning_when_source_stops(env: Env) -> None:
    api = FakeApi()
    _use_api(env, api)
    api.items = [item(1)]
    env.watch(provider="searchapi", query=SearchQuery(keyword="IXY"), requested_interval_s=30)
    env.scheduler.set_monitoring(True)
    await run_tick(env)
    api.next_status = [(503, {})] * 50
    for _ in range(20):
        env.clock.advance(60)
        await run_tick(env)
    acq = env.scheduler.status()["acquisition"]
    assert acq["autonomous_configured"] and not acq["autonomous_receiving"]
    assert acq["providers"][0]["age_s"] > 600


def test_companion_requires_human_and_repeated_snapshot_is_not_a_scan(env: Env) -> None:
    from tests.conftest import L

    env.watch(provider="companion", query=SearchQuery(keyword="IXY"))
    env.scheduler.monitoring = True
    batch = [L("c1", display_price=1_000_000, display_currency="VND", price=None)]
    r1 = env.scheduler.ingest_external("companion", SearchQuery(keyword="IXY"), batch)
    r2 = env.scheduler.ingest_external("companion", SearchQuery(keyword="IXY"), batch)
    assert r1["fresh"] and not r2["fresh"]
    outcomes = [r["outcome"] for r in env.db.query("SELECT outcome FROM scans ORDER BY id")]
    assert outcomes == ["ok", "no_new_snapshot"]
    m = compute_metrics(env.db, env.clock, 1)
    assert m["marketplace_scans_ok"] == 1 and m["no_new_snapshot"] == 1
    acq = env.scheduler.status()["acquisition"]
    assert acq["requires_human_interaction"] and not acq["autonomous_configured"]


def test_fixture_is_reported_as_synthetic(env: Env) -> None:
    env.watch()
    acq = env.scheduler.acquisition_status()
    assert acq["synthetic_only"] and not acq["autonomous_configured"]

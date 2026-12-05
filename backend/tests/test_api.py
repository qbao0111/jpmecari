from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.clock import FakeClock
from app.main import create_app
from tests.conftest import make_config

URL = "https://jp.mercari.com/search?keyword=%E3%83%87%E3%82%B8%E3%82%AB%E3%83%A1&price_max=9000&status=on_sale"


def mk_watch(client: TestClient, **kw):  # type: ignore[no-untyped-def]
    body = {"name": "Compact", "provider": "fixture", "query": {"keyword": "デジカメ"}, "max_price": 9000}
    body.update(kw)
    r = client.post("/api/watches", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_watch_crud_pause_duplicate(client: TestClient) -> None:
    w = mk_watch(client)
    assert w["original_search_url"].startswith("https://jp.mercari.com/search?")
    r = client.put(f"/api/watches/{w['id']}", json={**{k: w[k] for k in ("name", "provider", "query")}, "max_price": 7000})
    assert r.json()["max_price"] == 7000
    assert client.post(f"/api/watches/{w['id']}/pause").json()["enabled"] is False
    assert client.post(f"/api/watches/{w['id']}/resume").json()["enabled"] is True
    d = client.post(f"/api/watches/{w['id']}/duplicate").json()
    assert d["id"] != w["id"] and d["enabled"] is False
    assert len(client.get("/api/watches").json()) == 2
    assert client.delete(f"/api/watches/{w['id']}").status_code == 204
    assert client.get(f"/api/watches/{w['id']}").status_code == 404


def test_watch_validation(client: TestClient) -> None:
    assert client.post("/api/watches", json={"name": "", "provider": "fixture"}).status_code == 422
    assert client.post("/api/watches", json={"name": "x", "min_price": 10, "max_price": 5}).status_code == 422
    assert client.post("/api/watches", json={"name": "x", "provider": "nope"}).status_code == 422
    assert client.post("/api/watches", json={"name": "x", "search_url": "https://evil.com/search"}).status_code == 422
    assert client.post("/api/watches", json={"name": "x", "requested_interval_s": 1}).status_code == 422


def test_parse_url_endpoint(client: TestClient) -> None:
    r = client.post("/api/watches/parse-url", json={"url": URL})
    assert r.status_code == 200
    d = r.json()
    assert d["query"]["keyword"] == "デジカメ" and d["suggested"]["max_price"] == 9000
    assert client.post("/api/watches/parse-url", json={"url": "https://127.0.0.1/search"}).status_code == 422


def test_status_reports_fixture_and_paused_modes(client: TestClient) -> None:
    mk_watch(client)
    s = client.get("/api/status").json()
    assert s["overall"] == "paused" and s["data_modes"] == ["fixture"]
    s = client.post("/api/monitor/start").json()
    assert s["overall"] == "running"


def test_live_mercari_provider_reported_blocked(client: TestClient) -> None:
    provs = {p["name"]: p for p in client.get("/api/providers").json()}
    assert provs["mercari"]["mode"] == "blocked" and provs["mercari"]["health"]["status"] == "blocked"
    assert provs["fixture"]["mode"] == "fixture"
    mk_watch(client, provider="mercari")
    client.post("/api/monitor/start")
    s = client.get("/api/status").json()
    assert s["overall"] == "blocked"


def test_scan_now_and_feeds_and_csv(client: TestClient) -> None:
    mk_watch(client)
    r = client.post("/api/scan-now", json={}).json()
    assert r["results"][0]["started"]
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    client.portal.call(ctx.scheduler.wait_idle)  # type: ignore[union-attr]
    all_feed = client.get("/api/listings?feed=all").json()
    assert all_feed and all(x["is_fixture"] for x in all_feed)
    assert client.get("/api/listings?feed=deals").json() == []  # first scan = baseline
    assert len(client.get("/api/listings?feed=deals&include_baseline=true").json()) > 0
    csv = client.get("/api/scans.csv")
    assert csv.status_code == 200 and "request_ms" in csv.text.splitlines()[0]
    m = client.get("/api/metrics").json()
    assert m["scans_ok"] == 1 and m["creation_to_discovery_s"]["n"] == 0
    assert client.get("/api/metrics.csv").status_code == 200


def test_review_event(client: TestClient) -> None:
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    w = mk_watch(client)
    ctx.scheduler.monitoring = True
    from tests.conftest import L

    watch = ctx.watches.get(w["id"])
    ctx.scheduler.ingest.ingest([], [watch], "fixture", None)
    watch = ctx.watches.get(w["id"])
    res = ctx.scheduler.ingest.ingest([L("r1")], [watch], "fixture", None)
    eid = res.events[0]["event_id"]
    assert client.get("/api/status").json()["counts"]["unread"] == 1
    assert client.post(f"/api/events/{eid}/review").json()["ok"]
    assert client.get("/api/status").json()["counts"]["unread"] == 0
    assert client.post("/api/events/99999/review").status_code == 404


def test_settings_validation(client: TestClient) -> None:
    assert client.put("/api/settings", json={"vnd_per_jpy": 172.5}).json()["vnd_per_jpy"] == 172.5
    assert client.put("/api/settings", json={"request_budget_per_hour": 0}).status_code == 422
    assert client.put("/api/settings", json={"default_provider": "x"}).status_code == 422
    s = client.get("/api/settings").json()
    assert "companion_token" not in s and s["telegram"]["enabled"] is False and s["telegram"]["token_masked"] is None


def test_companion_ingest_flow(client: TestClient) -> None:
    ctx = client.app.state.ctx  # type: ignore[attr-defined]
    token = ctx.settings.secret("companion_token")
    mk_watch(client, provider="companion", query={"keyword": "デジカメ", "price_max": 9000, "status": "on_sale"},
             search_url=URL)
    batch = {"search_url": URL + "&sort=created_time&order=desc", "cards": [
        {"href": "/item/m11111111111", "title": "Canon IXY デジカメ", "price_text": "¥3,000"},
        {"href": "/item/m22222222222", "title": "Nikon COOLPIX", "price_text": "¥12,000"},
        {"href": "javascript:alert(1)", "title": "bad", "price_text": "¥1"},
    ]}
    assert client.post("/api/companion/ingest", json=batch, headers={"X-MH-Token": "wrong"}).status_code == 401
    assert client.post("/api/companion/ingest", json=batch, headers={"X-MH-Token": token}).status_code == 409
    client.post("/api/monitor/start")
    r = client.post("/api/companion/ingest", json=batch, headers={"X-MH-Token": token}).json()
    assert r["watches"] == ["Compact"] and r["retrieved"] == 2 and r["rejected_cards"] == 1
    assert r["new_deals"] == 0  # baseline
    batch["cards"].insert(0, {"href": "/item/m33333333333", "title": "SONY Cyber-shot", "price_text": "¥5,000"})
    r = client.post("/api/companion/ingest", json=batch, headers={"X-MH-Token": token}).json()
    assert r["new"] == 1 and r["new_deals"] == 1
    deals = client.get("/api/listings?feed=deals").json()
    assert deals[0]["url"] == "https://jp.mercari.com/item/m33333333333" and not deals[0]["is_fixture"]
    js = client.get("/api/companion/mercari-hunter.user.js").text
    assert token in js and "__MH_TOKEN__" not in js


def test_non_loopback_requires_token(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        create_app(make_config(tmp_path, host="0.0.0.0"), clock=FakeClock(), run_scheduler=False)


def test_dashboard_token_enforced(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, host="0.0.0.0", dashboard_token="s3cret-token"), clock=FakeClock(),
                     run_scheduler=False)
    with TestClient(app) as c:
        assert c.get("/api/status").status_code == 401
        assert c.get("/api/status", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
        assert c.get("/api/stream?token=wrong").status_code == 401


def test_security_headers(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_token_query_sets_cookie_for_spa(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, host="0.0.0.0", dashboard_token="s3cret-token"), clock=FakeClock(),
                     run_scheduler=False)
    with TestClient(app) as c:
        r = c.get("/?token=s3cret-token")
        assert "mh_token" in r.cookies or "mh_token" in c.cookies
        assert c.get("/api/status").status_code == 200


def test_unchanged_scan_shows_identical_earlier_snapshot(client: TestClient) -> None:
    c = client.app.state.ctx  # type: ignore[attr-defined]
    from app.models.schemas import Listing, SearchQuery, WatchIn

    q = SearchQuery(keyword="IXY")
    c.watches.create(WatchIn(name="w", provider="companion", query=q))
    c.scheduler.monitoring = True
    page = [Listing(marketplace="mercari", listing_id=f"m{i}", title=f"IXY {i}", price_jpy=1000) for i in range(3)]
    first = c.scheduler.ingest_external("companion", q, page)["scan_id"]
    second = c.scheduler.ingest_external("companion", q, page)["scan_id"]
    items = client.get(f"/api/scans/{second}/items").json()
    assert len(items) == 3 and items[0]["same_as_scan"] == first

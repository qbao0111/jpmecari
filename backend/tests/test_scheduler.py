import asyncio

from app.models.schemas import SearchQuery
from app.providers.base import AccessBlocked, ProviderCapabilities, ProviderMode, RateLimited, TransientProviderError
from tests.conftest import Env


async def run_tick(env: Env) -> list[str]:
    launched = await env.scheduler.tick()
    await env.scheduler.wait_idle()
    return launched


def scan_count(env: Env) -> int:
    return env.db.query_one("SELECT COUNT(*) n FROM scans")["n"]  # type: ignore[index]


async def test_runs_immediately_then_every_requested_interval(env: Env) -> None:
    env.watch(requested_interval_s=30)
    env.scheduler.set_monitoring(True)
    assert len(await run_tick(env)) == 1
    assert await run_tick(env) == []
    env.clock.advance(29)
    assert await run_tick(env) == []
    env.clock.advance(1)
    assert len(await run_tick(env)) == 1
    assert scan_count(env) == 2


async def test_no_scans_when_monitoring_stopped(env: Env) -> None:
    env.watch()
    assert await run_tick(env) == []


async def test_effective_interval_respects_budget_and_provider_minimum(env: Env) -> None:
    env.watch(requested_interval_s=5)
    env.scheduler.sync_groups()
    g = next(iter(env.scheduler.groups.values()))
    # budget 240/h with one group → 15 s
    assert env.scheduler.effective_interval(g) == 15
    env.settings.update(request_budget_per_hour=3600)
    assert env.scheduler.effective_interval(g) == 5  # fixture minimum

    orig = env.fixture.capabilities

    def slow_caps() -> ProviderCapabilities:
        c = orig()
        c.min_interval_s = 60
        return c

    env.fixture.capabilities = slow_caps  # type: ignore[method-assign]
    assert env.scheduler.effective_interval(g) == 60


async def test_status_exposes_requested_and_effective_separately(env: Env) -> None:
    env.watch(requested_interval_s=5)
    env.scheduler.sync_groups()
    g = env.scheduler.status()["groups"][0]
    assert g["requested_interval_s"] == 5 and g["effective_interval_s"] == 15


async def test_no_overlapping_runs_of_same_group(env: Env) -> None:
    env.watch(requested_interval_s=5)
    env.settings.update(request_budget_per_hour=3600)
    env.scheduler.set_monitoring(True)
    env.fixture.delay_s = 0.2  # real sleep inside fetch
    assert len(await env.scheduler.tick()) == 1
    env.clock.advance(100)
    assert await env.scheduler.tick() == []  # still in flight
    assert env.scheduler.scan_now()[0]["reason"] == "in_flight"
    await env.scheduler.wait_idle()
    assert scan_count(env) == 1


async def test_identical_queries_are_coalesced(env: Env) -> None:
    env.watch(name="A", query=SearchQuery(keyword="IXY"))
    env.watch(name="B", query=SearchQuery(keyword="IXY"), max_price=5000)
    env.watch(name="C", query=SearchQuery(keyword="COOLPIX"))
    env.settings.update(request_budget_per_hour=3600)
    env.scheduler.set_monitoring(True)
    await run_tick(env)
    assert len(env.scheduler.groups) == 2
    assert env.fixture.fetch_count == 2  # 3 watches, 2 requests


async def test_rate_limit_honors_retry_after(env: Env) -> None:
    env.watch(requested_interval_s=30)
    env.scheduler.set_monitoring(True)
    env.fixture.fail_next = [RateLimited(retry_after_s=120)]
    await run_tick(env)
    g = next(iter(env.scheduler.groups.values()))
    assert g.backoff_until is not None
    env.clock.advance(100)
    assert await run_tick(env) == []
    env.clock.advance(21)
    assert len(await run_tick(env)) == 1
    outcomes = [r["outcome"] for r in env.db.query("SELECT outcome FROM scans ORDER BY id")]
    assert outcomes == ["rate_limited", "ok"]


async def test_transient_errors_back_off_exponentially_and_recover(env: Env) -> None:
    env.watch(requested_interval_s=30)
    env.scheduler.set_monitoring(True)
    env.fixture.fail_next = [TransientProviderError("502", 502), TransientProviderError("502", 502)]
    await run_tick(env)
    g = next(iter(env.scheduler.groups.values()))
    first = (g.backoff_until - env.clock.now()).total_seconds()  # type: ignore[operator]
    env.clock.advance(first)
    await run_tick(env)
    second = (g.backoff_until - env.clock.now()).total_seconds()  # type: ignore[operator]
    assert (first, second) == (30, 60)
    env.clock.advance(second)
    await run_tick(env)
    assert g.consecutive_failures == 0 and g.last_error is None


async def test_provider_timeout_is_handled(env: Env) -> None:
    env.watch()
    env.settings.update(request_timeout_s=1)
    env.scheduler.set_monitoring(True)
    env.fixture.delay_s = 1.5
    await run_tick(env)
    row = env.db.query_one("SELECT outcome, error FROM scans")
    assert row["outcome"] == "timeout"  # type: ignore[index]


async def test_access_blocked_pauses_provider_until_resumed(env: Env) -> None:
    env.watch()
    env.scheduler.set_monitoring(True)
    env.fixture.fail_next = [AccessBlocked("captcha", 403)]
    await run_tick(env)
    assert "fixture" in env.scheduler.paused_providers
    assert env.scheduler.status()["overall"] == "blocked"
    env.clock.advance(3600)
    assert await run_tick(env) == []
    env.scheduler.resume_provider("fixture")
    env.clock.advance(60)
    assert len(await run_tick(env)) == 1


async def test_pause_survives_restart(env: Env) -> None:
    env.watch()
    env.scheduler.set_monitoring(True)
    env.fixture.fail_next = [AccessBlocked("captcha", 403)]
    await run_tick(env)
    fresh = Env.__new__(Env)
    fresh.__dict__.update(env.__dict__)
    from app.scheduler.scheduler import Scheduler

    s2 = Scheduler(env.db, env.providers, env.watches, env.settings, env.scans, env.ingest,
                   env.scheduler.notifier, env.bus, env.clock)
    assert "fixture" in s2.paused_providers and s2.monitoring


async def test_downtime_is_not_caught_up(env: Env) -> None:
    env.watch(requested_interval_s=30)
    env.scheduler.set_monitoring(True)
    await run_tick(env)
    env.clock.advance(600)  # e.g. laptop asleep for 10 minutes
    assert len(await run_tick(env)) == 1
    assert await run_tick(env) == []  # no burst of 20 missed scans
    assert scan_count(env) == 2


async def test_blocked_mercari_provider_is_never_fetched(env: Env) -> None:
    env.watch(provider="mercari")
    env.scheduler.set_monitoring(True)
    await run_tick(env)
    assert scan_count(env) == 0
    st = env.scheduler.status()
    assert st["groups"][0]["state"] == "blocked"
    assert env.scheduler.scan_now()[0]["reason"] == "provider_blocked"


async def test_unexpected_exception_does_not_crash(env: Env) -> None:
    env.watch()
    env.scheduler.set_monitoring(True)
    env.fixture.fail_next = [ValueError("boom")]
    await run_tick(env)
    assert env.db.query_one("SELECT outcome FROM scans")["outcome"] == "error"  # type: ignore[index]


async def test_manual_scan_respects_min_interval_and_budget(env: Env) -> None:
    env.watch()
    r = env.scheduler.scan_now()
    assert r[0]["started"]
    await env.scheduler.wait_idle()
    assert env.scheduler.scan_now()[0]["reason"] == "min_interval"
    env.clock.advance(6)
    assert env.scheduler.scan_now()[0]["started"]  # second burst token
    await env.scheduler.wait_idle()
    env.clock.advance(6)
    assert env.scheduler.scan_now()[0]["reason"] == "budget"


async def test_alert_dispatched_for_new_match(env: Env) -> None:
    env.fixture.simulate = True
    env.fixture.initial_visible = 3
    env.watch(requested_interval_s=30)
    q = env.bus.subscribe()
    env.scheduler.set_monitoring(True)
    await run_tick(env)  # baseline (3 visible)
    env.clock.advance(30)
    await run_tick(env)  # one more published
    msgs = []
    while not q.empty():
        msgs.append(q.get_nowait())
    alerts = [m for m in msgs if m.startswith("event: alert")]
    assert len(alerts) == 1
    row = env.db.query_one("SELECT alert_dispatched_at, alert_clients FROM deal_events WHERE kind='new'")
    assert row["alert_dispatched_at"] and row["alert_clients"] == 1  # type: ignore[index]


async def test_graceful_stop(env: Env) -> None:
    env.watch()
    env.scheduler.tick_s = 0.01
    env.scheduler.set_monitoring(True)
    await env.scheduler.start()
    await asyncio.sleep(0.05)
    await env.scheduler.stop()
    assert env.scheduler._loop_task.done()  # type: ignore[union-attr]


def test_fixture_mode_capabilities() -> None:
    from app.providers.fixture import FixtureProvider
    from app.providers.mercari import MercariProvider

    assert FixtureProvider().capabilities().mode == ProviderMode.FIXTURE
    assert MercariProvider().capabilities().mode == ProviderMode.BLOCKED


async def test_changing_interval_reschedules_from_last_start(env: Env) -> None:
    w = env.watch(requested_interval_s=30)
    env.settings.update(request_budget_per_hour=3600)
    env.scheduler.set_monitoring(True)
    await run_tick(env)
    from app.models.schemas import WatchIn

    env.watches.update(w.id, WatchIn(**{**w.model_dump(include=set(WatchIn.model_fields)), "requested_interval_s": 5}))
    env.clock.advance(5)
    assert len(await run_tick(env)) == 1  # not waiting for the old 30 s slot
    env.watches.update(w.id, WatchIn(**{**w.model_dump(include=set(WatchIn.model_fields)), "requested_interval_s": 120}))
    env.clock.advance(60)
    assert await run_tick(env) == []  # slower interval applies immediately too

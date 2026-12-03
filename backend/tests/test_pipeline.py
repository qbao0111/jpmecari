from pathlib import Path

from tests.conftest import Env, L


def events(env: Env, kind: str | None = None) -> list:
    sql = "SELECT * FROM deal_events" + (" WHERE kind = ?" if kind else "") + " ORDER BY id"
    return env.db.query(sql, (kind,) if kind else ())


def test_first_run_establishes_baseline_without_alerts(env: Env) -> None:
    w = env.watch(max_price=10000)
    res = env.ingest.ingest([L("a"), L("b"), L("c")], [w], "fixture", None)
    assert res.events == []
    assert res.baseline_events == 3
    assert env.watches.get(w.id).baseline_done  # type: ignore[union-attr]
    # Next batch: one genuinely new listing → one alertable event.
    w = env.watches.get(w.id)
    res = env.ingest.ingest([L("d"), L("a"), L("b")], [w], "fixture", None)  # type: ignore[list-item]
    assert [e["listing_id"] for e in res.events] == ["d"]
    assert res.new_listings == 1 and res.duplicates == 2


def test_duplicate_observations_do_not_create_duplicate_events(env: Env) -> None:
    w = env.watch()
    env.ingest.ingest([], [w], "fixture", None)  # baseline on empty
    w = env.watches.get(w.id)
    for _ in range(3):
        env.ingest.ingest([L("x"), L("x")], [w], "fixture", None)  # type: ignore[list-item]
    assert len(events(env, "new")) == 1
    assert env.db.query_one("SELECT COUNT(*) n FROM listings")["n"] == 1  # type: ignore[index]


def test_listing_matching_multiple_watches_gives_one_event_with_all_names(env: Env) -> None:
    w1 = env.watch(name="IXY")
    w2 = env.watch(name="Canon", include_keywords=["canon"])
    w3 = env.watch(name="Nikon only", include_keywords=["nikon"])
    env.ingest.ingest([], [w1, w2, w3], "fixture", None)
    ws = [env.watches.get(i) for i in (w1.id, w2.id, w3.id)]
    res = env.ingest.ingest([L("m", "Canon IXY 650")], ws, "fixture", None)  # type: ignore[arg-type]
    assert len(res.events) == 1
    assert res.events[0]["watch_names"] == ["IXY", "Canon"]


def test_new_for_second_watch_later_merges_names_without_realert(env: Env) -> None:
    w1 = env.watch(name="A")
    env.ingest.ingest([], [w1], "fixture", None)
    w1 = env.watches.get(w1.id)
    r1 = env.ingest.ingest([L("z")], [w1], "fixture", None)  # type: ignore[list-item]
    assert len(r1.events) == 1
    w2 = env.watch(name="B")
    env.ingest.ingest([], [w2], "fixture", None)
    w2 = env.watches.get(w2.id)
    r2 = env.ingest.ingest([L("z")], [w2], "fixture", None)  # type: ignore[list-item]
    assert r2.events == []
    import json

    assert json.loads(events(env, "new")[0]["watch_names"]) == ["A", "B"]


def test_price_drop_crossing_threshold_once_per_price(env: Env) -> None:
    w = env.watch(max_price=5000)
    env.ingest.ingest([L("p", price=8000)], [w], "fixture", None)  # baseline, not matching
    w = env.watches.get(w.id)
    r = env.ingest.ingest([L("p", price=4500)], [w], "fixture", None)  # type: ignore[list-item]
    assert [e["kind"] for e in r.events] == ["price_drop"]
    assert r.events[0]["event_price"] == 4500
    # Same observed price again → no new event.
    assert env.ingest.ingest([L("p", price=4500)], [w], "fixture", None).events == []  # type: ignore[list-item]
    row = env.db.query_one("SELECT price_jpy, last_price_jpy FROM listings")
    assert (row["price_jpy"], row["last_price_jpy"]) == (4500, 8000)  # type: ignore[index]


def test_price_drop_within_range_is_not_a_crossing(env: Env) -> None:
    w = env.watch(max_price=5000)
    env.ingest.ingest([L("p", price=4000)], [w], "fixture", None)
    w = env.watches.get(w.id)
    assert env.ingest.ingest([L("p", price=3500)], [w], "fixture", None).events == []  # type: ignore[list-item]


def test_missing_fields_do_not_erase_known_values(env: Env) -> None:
    w = env.watch()
    env.ingest.ingest([L("k", price=3000, condition="good", thumbnail_url="https://static.mercdn.net/a.jpg")], [w], "fixture", None)
    env.ingest.ingest([L("k", price=None)], [w], "fixture", None)
    row = env.db.query_one("SELECT * FROM listings")
    assert row["price_jpy"] == 3000 and row["condition"] == "good" and row["thumbnail_url"]  # type: ignore[index]


def test_sold_listing_not_alerted(env: Env) -> None:
    w = env.watch()
    env.ingest.ingest([], [w], "fixture", None)
    w = env.watches.get(w.id)
    assert env.ingest.ingest([L("s", status="sold")], [w], "fixture", None).events == []  # type: ignore[list-item]


def test_out_of_order_batch(env: Env) -> None:
    w = env.watch()
    env.ingest.ingest([L("1")], [w], "fixture", None)
    w = env.watches.get(w.id)
    r = env.ingest.ingest([L("1"), L("3"), L("2")], [w], "fixture", None)  # type: ignore[list-item]
    assert sorted(e["listing_id"] for e in r.events) == ["2", "3"]


def test_restart_persistence(tmp_path: Path) -> None:
    e1 = Env(tmp_path, "persist.db")
    w = e1.watch(max_price=9000)
    e1.ingest.ingest([L("a")], [w], "fixture", None)
    w = e1.watches.get(w.id)
    e1.ingest.ingest([L("b")], [w], "fixture", None)  # type: ignore[list-item]
    e1.db.close()

    e2 = Env(tmp_path, "persist.db")  # simulated restart, same database file
    w2 = e2.watches.get(w.id)
    assert w2 and w2.baseline_done and w2.max_price == 9000
    r = e2.ingest.ingest([L("b"), L("a"), L("c")], [w2], "fixture", None)
    assert [e["listing_id"] for e in r.events] == ["c"]  # no flood, no repeats
    assert e2.db.query_one("SELECT COUNT(*) n FROM deal_events WHERE kind='new'")["n"] == 2  # type: ignore[index]


def test_notify_disabled_watch_creates_no_alert(env: Env) -> None:
    w = env.watch(notify=False)
    env.ingest.ingest([], [w], "fixture", None)
    w = env.watches.get(w.id)
    assert env.ingest.ingest([L("n")], [w], "fixture", None).events == []  # type: ignore[list-item]


def test_processing_latency_under_one_second_for_large_batch(env: Env) -> None:
    import time

    ws = [env.watch(name=f"w{i}", include_keywords=["canon"], exclude_keywords=["ジャンク"]) for i in range(10)]
    env.ingest.ingest([], ws, "fixture", None)
    ws = [env.watches.get(w.id) for w in ws]
    batch = [L(f"id{i}", f"Canon IXY {i} デジカメ") for i in range(120)]
    t = time.perf_counter()
    env.ingest.ingest(batch, ws, "fixture", None)  # type: ignore[arg-type]
    assert time.perf_counter() - t < 1.0


def test_vnd_price_drop_crossing(env: Env) -> None:
    w = env.watch(price_currency="VND", max_price=1_000_000)
    env.ingest.ingest([L("v", price=None, display_price=1_200_000, display_currency="VND")], [w], "companion", None)
    w = env.watches.get(w.id)
    r = env.ingest.ingest([L("v", price=None, display_price=950_000, display_currency="VND")], [w], "companion", None)  # type: ignore[list-item]
    assert [e["kind"] for e in r.events] == ["price_drop"]
    assert r.events[0]["target_currency"] == "VND" and r.events[0]["target_max_price"] == 1_000_000
    again = env.ingest.ingest([L("v", price=None, display_price=950_000, display_currency="VND")], [w], "companion", None)  # type: ignore[list-item]
    assert again.events == []


def test_newest_on_page_is_first_within_one_batch(env) -> None:  # type: ignore[no-untyped-def]
    """Mercari lists newest first; within one refresh the top card must sort first in the feed."""
    from app.models.schemas import SearchQuery
    from tests.conftest import L

    env.watch(provider="companion", query=SearchQuery(keyword="IXY"))
    env.scheduler.monitoring = True
    env.scheduler.ingest_external("companion", SearchQuery(keyword="IXY"), [L("old1"), L("old2")])  # baseline
    env.scheduler.ingest_external(
        "companion", SearchQuery(keyword="IXY"), [L("top"), L("mid"), L("bottom"), L("old1"), L("old2")]
    )
    ids = [r["listing_id"] for r in env.db.query("SELECT listing_id FROM deal_events WHERE kind != 'baseline' ORDER BY id DESC")]
    assert ids == ["top", "mid", "bottom"]

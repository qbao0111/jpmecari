import json
import logging
from pathlib import Path

from app.logging_setup import JsonFormatter, redact, register_secret
from app.services.metrics import apply_retention, percentile
from tests.conftest import Env, L


def test_redacts_telegram_tokens_and_bearer() -> None:
    s = redact("token=123456789:AAH-abcdefghijklmnopqrstuvwxyz0123456 and Bearer abc.def.ghi1234")
    assert "AAH-abc" not in s and "abc.def" not in s


def test_redacts_registered_secret_in_log_records() -> None:
    register_secret("my-companion-secret-xyz")
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "using my-companion-secret-xyz now", None, None)
    out = json.loads(JsonFormatter().format(rec))
    assert "my-companion-secret-xyz" not in out["msg"]


def test_percentile() -> None:
    assert percentile([], 50) is None
    assert percentile([5], 95) == 5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5.5
    assert percentile(list(range(1, 101)), 95) == 95.05


def test_retention_keeps_deals(env: Env) -> None:
    w = env.watch()
    env.ingest.ingest([], [w], "fixture", None)
    w = env.watches.get(w.id)
    env.ingest.ingest([L("old"), L("deal")], [w], "fixture", None)  # type: ignore[list-item]
    env.db.execute("UPDATE deal_events SET kind = 'baseline' WHERE listing_id = 'old'")
    env.clock.advance(86400 * 40)
    apply_retention(env.db, env.clock, 30)
    ids = [r["listing_id"] for r in env.db.query("SELECT listing_id FROM listings")]
    assert ids == ["deal"]


def test_migrations_idempotent(tmp_path: Path) -> None:
    from app.db import Database

    db = Database(tmp_path / "m.db")
    assert db.migrate() == ["001_init.sql", "002_price_currency.sql", "003_freshness.sql", "004_exclude_accessories.sql", "005_telegram.sql"]
    assert db.migrate() == []
    assert db.query_one("PRAGMA journal_mode")[0] == "wal"  # type: ignore[index]


def test_transaction_rollback_on_crash(env: Env) -> None:
    w = env.watch()
    try:
        with env.db.tx() as c:
            c.execute("UPDATE watches SET name = 'changed' WHERE id = ?", (w.id,))
            raise RuntimeError("crash mid-transaction")
    except RuntimeError:
        pass
    assert env.watches.get(w.id).name == "w"  # type: ignore[union-attr]

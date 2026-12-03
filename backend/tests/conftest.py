from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.clock import FakeClock
from app.config import Config
from app.db import Database
from app.events import EventBus
from app.main import create_app
from app.models.schemas import Listing, SearchQuery, WatchIn
from app.notifications.base import LocalNotifier
from app.providers.companion import CompanionProvider
from app.providers.fixture import FixtureProvider
from app.providers.mercari import MercariProvider
from app.repositories.scans import ScanRepository
from app.repositories.settings import SettingsRepository
from app.repositories.watches import WatchRepository
from app.scheduler.scheduler import Scheduler
from app.services.pipeline import IngestService


def make_config(tmp: Path, **kw: object) -> Config:
    base = dict(
        host="127.0.0.1",
        port=8765,
        data_dir=tmp,
        db_path=tmp / "test.db",
        dashboard_token=None,
        default_provider="fixture",
        fixture_simulate=True,
        log_level="INFO",
        frontend_dist=tmp / "nofrontend",
    )
    base.update(kw)
    return Config(**base)  # type: ignore[arg-type]


class Env:
    def __init__(self, tmp: Path, db_name: str = "env.db") -> None:
        self.tmp = tmp
        self.clock = FakeClock()
        self.db = Database(tmp / db_name)
        self.db.migrate()
        self.bus = EventBus()
        self.fixture = FixtureProvider(simulate=False)
        self.providers = {"fixture": self.fixture, "companion": CompanionProvider(), "mercari": MercariProvider()}
        self.watches = WatchRepository(self.db, self.clock)
        self.settings = SettingsRepository(self.db)
        self.scans = ScanRepository(self.db)
        self.ingest = IngestService(self.db, self.clock)
        self.scheduler = Scheduler(
            self.db, self.providers, self.watches, self.settings, self.scans, self.ingest,
            LocalNotifier(self.db, self.bus, self.clock), self.bus, self.clock,
        )

    def watch(self, **kw: object):  # type: ignore[no-untyped-def]
        data: dict[str, object] = {"name": "w", "provider": "fixture"}
        data.update(kw)
        return self.watches.create(WatchIn(**data))  # type: ignore[arg-type]


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


@pytest.fixture
def client(tmp_path: Path):  # type: ignore[no-untyped-def]
    clock = FakeClock()
    app = create_app(make_config(tmp_path), clock=clock, run_scheduler=False)
    with TestClient(app) as c:
        c.clock = clock  # type: ignore[attr-defined]
        yield c


def L(lid: str, title: str = "Canon IXY デジカメ", price: int | None = 5000, **kw: object) -> Listing:
    return Listing(marketplace="fixture", listing_id=lid, title=title, price_jpy=price, is_fixture=True, **kw)  # type: ignore[arg-type]


Q = SearchQuery

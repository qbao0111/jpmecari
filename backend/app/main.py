"""Application factory: wires DB, providers, scheduler, notifier and API."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.clock import Clock
from app.config import Config, load_config
from app.db import Database
from app.events import EventBus
from app.logging_setup import register_secret
from app.notifications.base import LocalNotifier, MultiNotifier
from app.notifications.telegram import TelegramService
from app.providers.base import Provider
from app.providers.companion import CompanionProvider
from app.providers.fixture import FixtureProvider
from app.providers.mercari import MercariProvider
from app.providers.searchapi import SearchApiProvider
from app.repositories.scans import ScanRepository
from app.repositories.settings import SettingsRepository
from app.repositories.watches import WatchRepository
from app.scheduler.scheduler import Scheduler
from app.services.metrics import apply_retention
from app.services.pipeline import IngestService

log = logging.getLogger("mh.app")


@dataclass
class Context:
    config: Config
    clock: Clock
    db: Database
    bus: EventBus
    providers: dict[str, Provider]
    watches: WatchRepository
    settings: SettingsRepository
    scans: ScanRepository
    scheduler: Scheduler
    telegram: TelegramService


def build_context(
    config: Config,
    clock: Clock | None = None,
    providers: dict[str, Provider] | None = None,
    telegram_transport: Any = None,
) -> Context:
    clock = clock or Clock()
    db = Database(config.db_path)
    db.migrate()
    bus = EventBus()
    providers = providers or {
        "fixture": FixtureProvider(simulate=config.fixture_simulate),
        "companion": CompanionProvider(),
        "mercari": MercariProvider(),
        "searchapi": SearchApiProvider(config.searchapi_key, config.searchapi_max_per_hour),
    }
    watches = WatchRepository(db, clock)
    settings = SettingsRepository(db)
    if not db.query_one("SELECT 1 FROM settings WHERE key = 'default_provider'"):
        settings.update(default_provider=config.default_provider)
    scans = ScanRepository(db)
    telegram = TelegramService(
        db, settings, watches, clock, telegram_transport, config.telegram_bot_token, config.telegram_chat_id
    )
    notifier = MultiNotifier(LocalNotifier(db, bus, clock), telegram)
    scheduler = Scheduler(db, providers, watches, settings, scans, IngestService(db, clock), notifier, bus, clock)
    telegram.is_monitoring = lambda: scheduler.monitoring
    telegram.acquisition = scheduler.acquisition_status
    register_secret(config.dashboard_token)
    register_secret(config.searchapi_key)
    register_secret(settings.secret("companion_token"))
    return Context(config, clock, db, bus, providers, watches, settings, scans, scheduler, telegram)


def create_app(
    config: Config | None = None,
    clock: Clock | None = None,
    providers: dict[str, Provider] | None = None,
    run_scheduler: bool = True,
    telegram_transport: Any = None,
) -> FastAPI:
    config = config or load_config()
    if not config.is_loopback and not config.dashboard_token:
        raise RuntimeError(
            "Refusing to bind a non-loopback address without MH_DASHBOARD_TOKEN. "
            "Set MH_HOST=127.0.0.1 or configure a token."
        )
    ctx = build_context(config, clock, providers, telegram_transport)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        retention_task = None
        if run_scheduler:
            await ctx.scheduler.start()
            await ctx.telegram.start()

            async def retention_loop() -> None:
                while True:
                    try:
                        apply_retention(ctx.db, ctx.clock, ctx.settings.get().retention_days)
                    except Exception:
                        log.exception("retention failed")
                    await asyncio.sleep(3600)

            retention_task = asyncio.create_task(retention_loop())
        log.info("started", extra={"host": config.host, "port": config.port})
        try:
            yield
        finally:
            if retention_task:
                retention_task.cancel()
            await ctx.scheduler.stop()
            await ctx.telegram.stop()
            for p in ctx.providers.values():
                closer = getattr(p, "aclose", None)
                if closer:
                    await closer()
            ctx.db.close()
            log.info("stopped")

    app = FastAPI(title="Mercari Hunter", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.ctx = ctx

    @app.middleware("http")
    async def auth_and_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        token = config.dashboard_token
        path = request.url.path
        if token and path.startswith("/api/") and path != "/api/companion/ingest":
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            supplied = supplied or request.query_params.get("token", "") or request.cookies.get("mh_token", "")
            if supplied != token:
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
        resp: Response = await call_next(request)
        if token and request.query_params.get("token") == token and not path.startswith("/api/"):
            # Opening the dashboard once with ?token=... stores it for the SPA's API calls.
            resp.set_cookie("mh_token", token, httponly=True, samesite="strict")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        return resp

    from app.api.routes import router

    app.include_router(router)

    dist = config.frontend_dist
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str) -> Response:
            f = (dist / full_path).resolve()
            if full_path and f.is_file() and Path(dist.resolve()) in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def no_frontend() -> Response:
            return JSONResponse({"detail": "Frontend chưa được build. Chạy setup.bat (npm run build)."})

    return app

"""Key/value runtime settings stored in SQLite (editable from the dashboard)."""

from __future__ import annotations

import json
import secrets
from typing import Any

from pydantic import BaseModel, Field

from app.db import Database


class RuntimeSettings(BaseModel):
    monitoring_enabled: bool = False
    default_provider: str = "fixture"
    default_interval_s: int = Field(default=30, ge=5, le=3600)
    request_budget_per_hour: int = Field(default=240, ge=1, le=3600)
    request_timeout_s: float = Field(default=15.0, ge=1, le=120)
    vnd_per_jpy: float | None = Field(default=None, gt=0, le=10000)
    retention_days: int = Field(default=30, ge=1, le=365)
    stale_after_s: int = Field(default=600, ge=30, le=86400)
    # Telegram (Phase C). The bot token is a secret (see set_secret), never part of these settings.
    telegram_enabled: bool = False
    telegram_chat_id: str | None = Field(default=None, max_length=40, pattern=r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$")
    telegram_send_photos: bool = True
    telegram_price_drop: bool = True
    telegram_health: bool = False
    telegram_expire_s: int = Field(default=300, ge=30, le=86400)


TELEGRAM_FIELDS = {k for k in RuntimeSettings.model_fields if k.startswith("telegram_")}
EDITABLE = set(RuntimeSettings.model_fields) - {"monitoring_enabled"} - TELEGRAM_FIELDS


class SettingsRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _raw(self) -> dict[str, Any]:
        return {r["key"]: json.loads(r["value"]) for r in self.db.query("SELECT key, value FROM settings")}

    def get(self) -> RuntimeSettings:
        raw = self._raw()
        return RuntimeSettings(**{k: v for k, v in raw.items() if k in RuntimeSettings.model_fields})

    def update(self, **changes: Any) -> RuntimeSettings:
        merged = self.get().model_dump() | changes
        validated = RuntimeSettings(**merged)
        with self.db.tx() as c:
            for k in changes:
                c.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, json.dumps(getattr(validated, k))),
                )
        return validated

    def get_secret(self, key: str) -> str | None:
        r = self.db.query_one("SELECT value FROM settings WHERE key = ?", (f"secret:{key}",))
        return str(json.loads(r["value"])) if r else None

    def set_secret(self, key: str, value: str | None) -> None:
        if value:
            self.db.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (f"secret:{key}", json.dumps(value)),
            )
        else:
            self.db.execute("DELETE FROM settings WHERE key = ?", (f"secret:{key}",))

    def secret(self, key: str) -> str:
        """Generated local secret (e.g. companion token); created on first use."""
        r = self.db.query_one("SELECT value FROM settings WHERE key = ?", (f"secret:{key}",))
        if r:
            return str(json.loads(r["value"]))
        val = secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (f"secret:{key}", json.dumps(val))
        )
        return self.secret(key)

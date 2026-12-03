"""Process configuration from environment / .env (secrets never go to the frontend)."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Config:
    host: str
    port: int
    data_dir: Path
    db_path: Path
    dashboard_token: str | None
    default_provider: str
    fixture_simulate: bool
    log_level: str
    frontend_dist: Path
    searchapi_key: str | None = None
    searchapi_max_per_hour: int = 120
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    @property
    def is_loopback(self) -> bool:
        if self.host == "localhost":
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False


def load_config(env_file: Path | None = None) -> Config:
    load_dotenv(env_file or ROOT / ".env")
    data_dir = Path(os.environ.get("MH_DATA_DIR", ROOT / "data"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    return Config(
        host=os.environ.get("MH_HOST", "127.0.0.1"),
        port=int(os.environ.get("MH_PORT", "8765")),
        data_dir=data_dir,
        db_path=data_dir / "mercari_hunter.db",
        dashboard_token=os.environ.get("MH_DASHBOARD_TOKEN") or None,
        default_provider=os.environ.get("MH_DEFAULT_PROVIDER", "fixture"),
        fixture_simulate=os.environ.get("MH_FIXTURE_SIMULATE", "1") not in ("0", "false", "no"),
        log_level=os.environ.get("MH_LOG_LEVEL", "INFO"),
        frontend_dist=ROOT / "frontend" / "dist",
        searchapi_key=os.environ.get("MH_SEARCHAPI_KEY") or None,
        searchapi_max_per_hour=int(os.environ.get("MH_SEARCHAPI_MAX_PER_HOUR", "120")),
        telegram_bot_token=os.environ.get("TELEGRAM_BOT_TOKEN") or None,
        telegram_chat_id=os.environ.get("TELEGRAM_CHAT_ID") or None,
    )

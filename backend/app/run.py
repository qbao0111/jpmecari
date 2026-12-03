"""Entry point: single-instance lock + uvicorn. Usage: python -m app.run [--init-db]"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import uvicorn

from app.config import load_config
from app.db import Database
from app.logging_setup import setup_logging


class InstanceLock:
    """OS-level exclusive lock on data/mercari-hunter.lock; released automatically on exit."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.fh: Any = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")  # noqa: SIM115
        try:
            if os.name == "nt":
                import msvcrt

                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # type: ignore[attr-defined]
        except OSError:
            self.fh.close()
            self.fh = None
            return False
        return True


def main() -> int:
    cfg = load_config()
    if "--init-db" in sys.argv:
        applied = Database(cfg.db_path).migrate()
        print(f"Database ready at {cfg.db_path} (applied: {applied or 'none'})")
        return 0
    setup_logging(cfg.data_dir / "logs", cfg.log_level)
    lock = InstanceLock(cfg.data_dir / "mercari-hunter.lock")
    if not lock.acquire():
        print("Mercari Hunter is already running (lock held). Not starting a second worker.")
        return 3
    from app.main import create_app

    app = create_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

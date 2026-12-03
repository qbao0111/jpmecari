"""Back up data/mercari_hunter.db using SQLite's online backup API (works while running)."""

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "data" / "mercari_hunter.db"
dest_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "data" / "backups"
dest_dir.mkdir(parents=True, exist_ok=True)
dest = dest_dir / f"mercari_hunter-{datetime.now():%Y%m%d-%H%M%S}.db"
with sqlite3.connect(src) as s, sqlite3.connect(dest) as d:
    s.backup(d)
print(f"Backup written to {dest}")

"""Start the backend for Playwright on a throwaway data dir (fixture provider, no network)."""

import os
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
tmp_root = root / ".cache" / "tmp"
tmp_root.mkdir(parents=True, exist_ok=True)
os.environ["MH_DATA_DIR"] = tempfile.mkdtemp(prefix="e2e-", dir=tmp_root)
os.environ["MH_PORT"] = os.environ.get("MH_PORT", "8799")
os.environ["MH_DEFAULT_PROVIDER"] = "fixture"
os.environ["MH_FIXTURE_SIMULATE"] = "1"
sys.path.insert(0, str(root / "backend"))
os.chdir(root / "backend")

from app.run import main  # noqa: E402

sys.exit(main())

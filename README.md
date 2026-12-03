# Mercari Hunter

Local-first deal monitor for Mercari Japan (second-hand digital cameras). Runs on `127.0.0.1` only; never buys anything.

- Quick start: `setup.bat` once, then `start.bat` → http://127.0.0.1:8765/
- UAT guide (Vietnamese): [docs/LOCAL_TEST_GUIDE.md](docs/LOCAL_TEST_GUIDE.md)
- Status / handoff: [docs/HANDOFF.md](docs/HANDOFF.md)
- Data-source research: [docs/DATA_SOURCE_FEASIBILITY.md](docs/DATA_SOURCE_FEASIBILITY.md)
- Telegram notifications: [docs/TELEGRAM_SETUP.md](docs/TELEGRAM_SETUP.md) · [Phase C report](docs/PHASE_C_TELEGRAM_REPORT.md)

**Alerts:** desktop notification + sound in the dashboard, and Telegram (official Bot API, local outbox, works with the dashboard closed while the backend runs).

**Data sources:** `fixture` (synthetic), `companion` (manual — your own browser), `searchapi` (autonomous, paid third-party API, opt-in via `MH_SEARCHAPI_KEY`). There is no free, Mercari-authorized autonomous source.

Stack: Python 3.12 · FastAPI · SQLite (WAL) · React + TypeScript + Vite + Tailwind · SSE.
Tests: `cd backend && ..\.venv\Scripts\python -m pytest` · `cd frontend && npx vitest run && npx playwright test`.

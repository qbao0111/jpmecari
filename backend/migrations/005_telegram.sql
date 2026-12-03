-- Phase C: Telegram notifications. Existing watches keep baselines/history; new columns default to on
-- (the global Telegram toggle, off by default, still gates everything).
ALTER TABLE watches ADD COLUMN telegram_enabled INTEGER NOT NULL DEFAULT 1;
ALTER TABLE watches ADD COLUMN telegram_new INTEGER NOT NULL DEFAULT 1;
ALTER TABLE watches ADD COLUMN telegram_price_drop INTEGER NOT NULL DEFAULT 1;

CREATE TABLE telegram_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER REFERENCES deal_events(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,                 -- new | price_drop | health | test
    dedup_key TEXT NOT NULL UNIQUE,     -- event:<id> → one job per deal event, ever
    payload TEXT,                       -- text for health/test jobs
    status TEXT NOT NULL,               -- pending | sending | sent | failed | expired | unknown | cancelled
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,           -- queued at
    detected_at TEXT NOT NULL,          -- deal event created (listing discovered)
    next_attempt_at TEXT NOT NULL,
    sent_at TEXT,
    message_id INTEGER,
    delivery_method TEXT,               -- photo | text
    last_error TEXT,
    queue_ms REAL,                      -- detection → queued
    delivery_ms REAL,                   -- queued → Telegram accepted
    total_ms REAL                       -- detection → Telegram accepted
);
CREATE INDEX idx_outbox_due ON telegram_outbox(status, next_attempt_at);
CREATE INDEX idx_outbox_created ON telegram_outbox(created_at);

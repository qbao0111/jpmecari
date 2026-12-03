-- Mercari Hunter initial schema. Timestamps are ISO-8601 UTC strings with milliseconds.

CREATE TABLE watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    search_url TEXT,
    query_json TEXT NOT NULL,
    query_key TEXT NOT NULL,
    include_keywords TEXT NOT NULL DEFAULT '[]',
    include_mode TEXT NOT NULL DEFAULT 'any' CHECK (include_mode IN ('any', 'all')),
    exclude_keywords TEXT NOT NULL DEFAULT '[]',
    min_price INTEGER,
    max_price INTEGER,
    conditions TEXT NOT NULL DEFAULT '[]',
    allow_unknown_condition INTEGER NOT NULL DEFAULT 1,
    available_only INTEGER NOT NULL DEFAULT 1,
    priority INTEGER NOT NULL DEFAULT 0,
    notify INTEGER NOT NULL DEFAULT 1,
    notify_price_drop INTEGER NOT NULL DEFAULT 1,
    requested_interval_s INTEGER NOT NULL DEFAULT 30,
    enabled INTEGER NOT NULL DEFAULT 1,
    baseline_done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE listings (
    marketplace TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    title TEXT NOT NULL,
    price_jpy INTEGER,
    price_is_estimated INTEGER NOT NULL DEFAULT 0,
    display_price INTEGER,
    display_currency TEXT,
    condition TEXT,
    status TEXT NOT NULL DEFAULT 'unknown',
    thumbnail_url TEXT,
    url TEXT,
    created_at_source TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_price_jpy INTEGER,
    is_fixture INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL,
    PRIMARY KEY (marketplace, listing_id)
);
CREATE INDEX idx_listings_first_seen ON listings (first_seen_at DESC);
CREATE INDEX idx_listings_last_seen ON listings (last_seen_at);

-- Which listings each watch has already evaluated (per-watch "newness").
CREATE TABLE watch_seen (
    watch_id INTEGER NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    marketplace TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (watch_id, marketplace, listing_id)
);

-- One event per listing per kind (price_drop: per observed price). price_key = price or 0.
CREATE TABLE deal_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    marketplace TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('new', 'price_drop', 'baseline')),
    price_key INTEGER NOT NULL,
    price_jpy INTEGER,
    watch_ids TEXT NOT NULL,
    watch_names TEXT NOT NULL,
    target_max_price INTEGER,
    created_at TEXT NOT NULL,
    alert_dispatched_at TEXT,
    alert_clients INTEGER,
    reviewed_at TEXT,
    scan_id INTEGER,
    UNIQUE (marketplace, listing_id, kind, price_key)
);
CREATE INDEX idx_events_created ON deal_events (created_at DESC);

CREATE TABLE scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_key TEXT NOT NULL,
    provider TEXT NOT NULL,
    trigger TEXT NOT NULL,
    watch_ids TEXT NOT NULL,
    scheduled_at TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    request_ms REAL,
    processing_ms REAL,
    http_status INTEGER,
    retrieved INTEGER,
    new_count INTEGER,
    matched INTEGER,
    new_deals INTEGER,
    duplicates INTEGER,
    alert_dispatched_at TEXT,
    outcome TEXT,
    error TEXT
);
CREATE INDEX idx_scans_started ON scans (started_at DESC);
CREATE INDEX idx_scans_group ON scans (group_key, started_at);

-- Search-result snapshot per scan (order as returned by the provider).
CREATE TABLE scan_items (
    scan_id INTEGER NOT NULL REFERENCES scans (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    marketplace TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    price_jpy INTEGER,
    is_new INTEGER NOT NULL,
    PRIMARY KEY (scan_id, position)
);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE provider_state (
    provider TEXT PRIMARY KEY,
    paused INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    updated_at TEXT NOT NULL
);

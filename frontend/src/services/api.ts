// Typed client for the local backend. Same origin; no secrets live in the frontend.

export type Currency = 'VND' | 'JPY';
export type Condition = 'new' | 'like_new' | 'good' | 'fair' | 'poor' | 'bad';

export interface SearchQuery {
  keyword: string;
  exclude_keyword: string;
  price_min: number | null;
  price_max: number | null;
  condition_ids: number[];
  status: 'on_sale' | 'all';
  category_id: string | null;
  brand_id: string | null;
}

export interface WatchIn {
  name: string;
  provider: string;
  search_url: string | null;
  query: SearchQuery;
  include_keywords: string[];
  include_mode: 'any' | 'all';
  exclude_keywords: string[];
  price_currency: Currency;
  min_price: number | null;
  max_price: number | null;
  conditions: Condition[];
  allow_unknown_condition: boolean;
  available_only: boolean;
  exclude_accessories: boolean;
  telegram_enabled: boolean;
  telegram_new: boolean;
  telegram_price_drop: boolean;
  priority: number;
  notify: boolean;
  notify_price_drop: boolean;
  requested_interval_s: number;
  enabled: boolean;
}

export interface Watch extends WatchIn {
  id: number;
  query_key: string;
  baseline_done: boolean;
  created_at: string;
  updated_at: string;
  original_search_url: string;
  provider_mode: string;
  latest_match: { created_at: string; title: string } | null;
  next_scan: string | null;
  effective_interval_s: number | null;
}

export interface ListingRow {
  marketplace: string;
  listing_id: string;
  title: string;
  price_jpy: number | null;
  price_is_estimated: boolean;
  display_price: number | null;
  display_currency: string | null;
  condition: Condition | null;
  status: string;
  thumbnail_url: string | null;
  url: string | null;
  created_at_source: string | null;
  first_seen_at: string;
  last_seen_at: string;
  last_price_jpy: number | null;
  is_fixture: boolean;
  source_provider: string;
  watch_names: string[];
  event_id: number | null;
  kind?: 'new' | 'price_drop' | 'baseline';
  event_price?: number | null;
  target_max_price?: number | null;
  target_currency?: Currency | null;
  event_created_at?: string;
  alert_dispatched_at?: string | null;
  reviewed_at?: string | null;
}

export interface GroupStatus {
  key: string;
  provider: string;
  provider_mode: string;
  watch_ids: number[];
  requested_interval_s: number;
  effective_interval_s: number;
  next_due: string | null;
  state: string;
  consecutive_failures: number;
  backoff_until: string | null;
  last_started: string | null;
  last_success: string | null;
  last_error: string | null;
  budget_deferred: number;
  blocked_reason: string | null;
}

export interface ScanRow {
  id: number;
  group_key: string;
  provider: string;
  trigger: string;
  watch_ids: string;
  scheduled_at: string | null;
  started_at: string;
  finished_at: string | null;
  request_ms: number | null;
  processing_ms: number | null;
  http_status: number | null;
  retrieved: number | null;
  new_count: number | null;
  matched: number | null;
  new_deals: number | null;
  duplicates: number | null;
  alert_dispatched_at: string | null;
  outcome: string | null;
  error: string | null;
  acquisition?: string | null;
  source_fresh?: number | null;
  snapshot_hash?: string | null;
  newest_created_at?: string | null;
}

export interface AcquisitionProvider {
  provider: string;
  label: string;
  mode: string;
  acquisition: 'autonomous' | 'manual' | 'synthetic' | 'none';
  requires_human_interaction: boolean;
  last_fresh_snapshot_at: string | null;
  last_batch_at?: string | null;
  age_s: number | null;
  expected_interval_s: number | null;
  receiving_fresh_data: boolean;
}

export interface Acquisition {
  providers: AcquisitionProvider[];
  autonomous_configured: boolean;
  autonomous_receiving: boolean;
  requires_human_interaction: boolean;
  synthetic_only: boolean;
}

export interface Status {
  monitoring: boolean;
  overall: 'running' | 'paused' | 'degraded' | 'blocked';
  data_modes: string[];
  paused_providers: Record<string, string>;
  groups: GroupStatus[];
  now: string;
  counts: {
    active_watches: number;
    watches: number;
    listings: number;
    matches_today: number;
    alerts_today: number;
    unread: number;
    scans_total: number;
  };
  last_successful_scan: ScanRow | null;
  last_scan: ScanRow | null;
  last_marketplace_scan?: ScanRow | null;
  acquisition?: Acquisition;
  companion_last_batch: string | null;
  stale: { group: string; age_s: number | null }[];
  recent_errors: ScanRow[];
  dashboard_clients: number;
}

export interface Stat {
  n: number;
  p50: number | null;
  p95: number | null;
  max: number | null;
}

export interface Metrics {
  window_hours: number;
  scans_total: number;
  scans_ok: number;
  scans_failed: number;
  error_rate: number | null;
  scans_last_hour: number;
  request_ms: Stat;
  processing_ms: Stat;
  scheduler_delay_ms: Stat;
  effective_interval_s: Stat;
  discovery_to_alert_ms: Stat;
  scan_start_to_alert_ms: Stat;
  alerts_sent: number;
  alerts_without_dashboard: number;
  rate_limit_events: number;
  creation_to_discovery_s?: Stat;
  fresh_snapshot_interval_s?: Stat;
  marketplace_scans_ok?: number;
  autonomous_scans_ok?: number;
  synthetic_scans_ok?: number;
  no_new_snapshot?: number;
  telegram?: TelegramMetrics;
  memory_rss_mb: number | null;
}

export interface Settings {
  monitoring_enabled: boolean;
  default_provider: string;
  default_interval_s: number;
  request_budget_per_hour: number;
  request_timeout_s: number;
  vnd_per_jpy: number | null;
  retention_days: number;
  stale_after_s: number;
  telegram: TelegramStatus;
  searchapi?: {
    configured: boolean;
    requests_this_process: number;
    max_requests_per_hour: number | null;
    requests_per_month_per_query: Record<string, number>;
    pricing_note: string;
  };
}

export interface TelegramStatus {
  enabled: boolean;
  token_set: boolean;
  token_masked: string | null;
  chat_id: string | null;
  send_photos: boolean;
  price_drop: boolean;
  health: boolean;
  expire_s: number;
  active: boolean;
  connection: { ok: boolean | null; bot?: string; error?: string; checked_at?: string };
  blocked_reason: string | null;
  last_sent_at: string | null;
  pending: number;
  failed: number;
  unknown: number;
  expired: number;
  sent: number;
  duplicates_prevented: number;
}

export interface TelegramMetrics {
  queue_ms: Stat;
  delivery_ms: Stat;
  total_ms: Stat;
  photo: number;
  text: number;
  sent: number;
  failed: number;
  pending: number;
  expired: number;
  unknown: number;
  cancelled: number;
  duplicates_prevented: number;
}

export interface ProviderInfo {
  name: string;
  mode: string;
  label: string;
  supports_polling: boolean;
  min_interval_s: number;
  max_requests_per_hour: number | null;
  fields: string[];
  creation_timestamp: boolean;
  description: string;
  acquisition?: string;
  requires_human_interaction?: boolean;
  health: { ok: boolean; status: string; detail: string };
  paused: string | null;
}

export interface ParsedUrl {
  query: SearchQuery;
  recognized: Record<string, string>;
  ignored: string[];
  unsupported: string[];
  canonical_url: string;
  suggested: {
    name: string;
    min_price: number | null;
    max_price: number | null;
    conditions: Condition[];
    available_only: boolean;
  };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const d = await r.json();
      msg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(r.status, msg);
  }
  if (r.status === 204) return undefined as T;
  return r.json() as Promise<T>;
}

export const api = {
  status: () => req<Status>('GET', '/api/status'),
  providers: () => req<ProviderInfo[]>('GET', '/api/providers'),
  resumeProvider: (name: string) => req<Status>('POST', `/api/providers/${name}/resume`),
  start: () => req<Status>('POST', '/api/monitor/start'),
  stop: () => req<Status>('POST', '/api/monitor/stop'),
  scanNow: (watch_id?: number) =>
    req<{ results: { group: string; started: boolean; reason: string | null }[] }>('POST', '/api/scan-now', {
      watch_id: watch_id ?? null,
    }),
  watches: () => req<Watch[]>('GET', '/api/watches'),
  createWatch: (w: WatchIn) => req<Watch>('POST', '/api/watches', w),
  updateWatch: (id: number, w: WatchIn) => req<Watch>('PUT', `/api/watches/${id}`, w),
  deleteWatch: (id: number) => req<void>('DELETE', `/api/watches/${id}`),
  pauseWatch: (id: number) => req<Watch>('POST', `/api/watches/${id}/pause`),
  resumeWatch: (id: number) => req<Watch>('POST', `/api/watches/${id}/resume`),
  duplicateWatch: (id: number) => req<Watch>('POST', `/api/watches/${id}/duplicate`),
  parseUrl: (url: string) => req<ParsedUrl>('POST', '/api/watches/parse-url', { url }),
  preview: (w: WatchIn) =>
    req<{ evaluated: number; matched_count: number; matched: ListingRow[]; rejected: Record<string, number> }>(
      'POST',
      '/api/watches/preview',
      w,
    ),
  presets: () =>
    req<{
      camera: Record<string, { label: string; include_keywords: string[]; exclude_keywords: string[]; include_mode: 'any' | 'all' }>;
      conditions: Record<Condition, string>;
    }>('GET', '/api/presets'),
  listings: (feed: 'all' | 'deals', sort: string, limit = 150) =>
    req<ListingRow[]>('GET', `/api/listings?feed=${feed}&sort=${sort}&limit=${limit}`),
  review: (eventId: number) => req<{ ok: boolean }>('POST', `/api/events/${eventId}/review`),
  reviewAll: () => req<{ updated: number }>('POST', '/api/events/review-all'),
  scans: (limit = 200) => req<ScanRow[]>('GET', `/api/scans?limit=${limit}`),
  scanItems: (id: number) => req<(ListingRow & { position: number; is_new: number; observed_price: number | null; same_as_scan?: number })[]>(
    'GET',
    `/api/scans/${id}/items`,
  ),
  metrics: (hours = 24) => req<Metrics>('GET', `/api/metrics?hours=${hours}`),
  settings: () => req<Settings>('GET', '/api/settings'),
  saveSettings: (s: Partial<Settings>) => req<Settings>('PUT', '/api/settings', s),
  testAlert: () => req<{ delivered_to_dashboards: number }>('POST', '/api/alerts/test'),
  telegram: () => req<TelegramStatus>('GET', '/api/telegram'),
  saveTelegram: (body: Partial<{ enabled: boolean; bot_token: string; chat_id: string; send_photos: boolean; price_drop: boolean; health: boolean; expire_s: number }>) =>
    req<TelegramStatus>('PUT', '/api/telegram', body),
  telegramVerify: () => req<{ ok: boolean | null; bot?: string; error?: string }>('POST', '/api/telegram/verify'),
  telegramDetectChat: () =>
    req<{ ok: boolean; candidates: { chat_id: string; name: string; username?: string }[]; saved: string | null; error: string | null }>(
      'POST',
      '/api/telegram/detect-chat',
    ),
  telegramTestDeal: () =>
    req<{ ok: boolean; status: string; error: string | null; delivery_ms: number | null; method?: string | null }>('POST', '/api/telegram/test-deal'),
  telegramTest: () => req<{ ok: boolean; status: string; error: string | null; delivery_ms: number | null }>('POST', '/api/telegram/test'),
  logs: () =>
    req<{ records: Record<string, unknown>[]; rate_limit_events: ScanRow[] }>('GET', '/api/logs'),
};

export function emptyQuery(): SearchQuery {
  return {
    keyword: '',
    exclude_keyword: '',
    price_min: null,
    price_max: null,
    condition_ids: [],
    status: 'on_sale',
    category_id: null,
    brand_id: null,
  };
}

export function emptyWatch(provider = 'fixture', interval = 30, currency: Currency = 'VND'): WatchIn {
  return {
    name: '',
    provider,
    search_url: null,
    query: emptyQuery(),
    include_keywords: [],
    include_mode: 'any',
    exclude_keywords: [],
    price_currency: currency,
    min_price: null,
    max_price: null,
    conditions: [],
    allow_unknown_condition: true,
    available_only: true,
    exclude_accessories: true,
    telegram_enabled: true,
    telegram_new: true,
    telegram_price_drop: true,
    priority: 0,
    notify: true,
    notify_price_drop: true,
    requested_interval_s: interval,
    enabled: true,
  };
}

export function toWatchIn(w: Watch): WatchIn {
  const { id: _i, query_key: _q, baseline_done: _b, created_at: _c, updated_at: _u, original_search_url: _o,
    provider_mode: _p, latest_match: _l, next_scan: _n, effective_interval_s: _e, ...rest } = w;
  return rest;
}

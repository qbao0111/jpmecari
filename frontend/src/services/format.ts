import type { Currency, ListingRow } from './api';

const jpy = new Intl.NumberFormat('ja-JP');
const vnd = new Intl.NumberFormat('vi-VN');

export function fmtJpy(n: number | null | undefined): string {
  return n == null ? '—' : `¥${jpy.format(n)}`;
}

export function fmtVnd(n: number | null | undefined): string {
  return n == null ? '—' : `${vnd.format(Math.round(n))} ₫`;
}

/** Local time with second precision, e.g. 14:03:27 (plus date if not today). */
export function fmtTime(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return '—';
  const d = new Date(iso);
  const t = d.toLocaleTimeString('vi-VN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
  if (d.toDateString() === now.toDateString()) return t;
  return `${d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' })} ${t}`;
}

export function fmtAgo(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return '—';
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, '0')}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}m`;
  return `${Math.floor(s / 86400)}d`;
}

export function fmtMs(n: number | null | undefined): string {
  if (n == null) return '—';
  return n >= 1000 ? `${(n / 1000).toFixed(2)} s` : `${n.toFixed(n < 10 ? 1 : 0)} ms`;
}

export function secondsUntil(iso: string | null | undefined, now: number = Date.now()): number | null {
  if (!iso) return null;
  return Math.max(0, Math.ceil((new Date(iso).getTime() - now) / 1000));
}

export function fmtPrice(n: number | null | undefined, cur: Currency): string {
  return cur === 'VND' ? fmtVnd(n) : fmtJpy(n);
}

type PriceFields = Pick<ListingRow, 'display_currency' | 'display_price' | 'price_jpy' | 'price_is_estimated'>;

/** Same rule as the backend matcher: VND = value Mercari showed, else JPY × rate (estimate). */
export function priceIn(row: PriceFields, cur: Currency, rate: number | null): { value: number; estimated: boolean } | null {
  if (cur === 'VND') {
    if (row.display_currency === 'VND' && row.display_price != null) return { value: row.display_price, estimated: false };
    if (row.price_jpy != null && rate) return { value: Math.round(row.price_jpy * rate), estimated: true };
    return null;
  }
  if (row.price_jpy != null) return { value: row.price_jpy, estimated: row.price_is_estimated };
  return null;
}

/** Percent below target max price (positive = cheaper than target). */
export function discountPct(price: number | null | undefined, target: number | null | undefined): number | null {
  if (price == null || !target) return null;
  return Math.round(((target - price) / target) * 100);
}

export type SortKey = 'discovered' | 'price' | 'discount';

export function rowDiscount(r: ListingRow, rate: number | null): number | null {
  if (!r.target_max_price) return null;
  const p = priceIn(r, r.target_currency ?? 'JPY', rate);
  return discountPct(p?.value, r.target_max_price);
}

export function sortRows(rows: ListingRow[], key: SortKey, cur: Currency = 'JPY', rate: number | null = null): ListingRow[] {
  const out = [...rows];
  if (key === 'discovered') {
    out.sort((a, b) => (b.event_created_at ?? b.first_seen_at).localeCompare(a.event_created_at ?? a.first_seen_at));
  } else if (key === 'price') {
    out.sort((a, b) => (priceIn(a, cur, rate)?.value ?? Infinity) - (priceIn(b, cur, rate)?.value ?? Infinity));
  } else {
    out.sort((a, b) => (rowDiscount(b, rate) ?? -Infinity) - (rowDiscount(a, rate) ?? -Infinity));
  }
  return out;
}

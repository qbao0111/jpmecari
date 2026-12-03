import { describe, expect, it } from 'vitest';
import type { ListingRow } from '../../src/services/api';
import { discountPct, fmtJpy, fmtVnd, priceIn, rowDiscount, secondsUntil, sortRows } from '../../src/services/format';

const row = (o: Partial<ListingRow>): ListingRow => ({
  marketplace: 'mercari', listing_id: 'm1', title: 't', price_jpy: null, price_is_estimated: false,
  display_price: null, display_currency: null, condition: null, status: 'on_sale', thumbnail_url: null, url: null,
  created_at_source: null, first_seen_at: '2026-01-01T00:00:00.000Z', last_seen_at: '2026-01-01T00:00:00.000Z',
  last_price_jpy: null, is_fixture: false, source_provider: 'companion', watch_names: [], event_id: null, ...o,
});

describe('price helpers', () => {
  it('formats JPY and VND', () => {
    expect(fmtJpy(12800)).toBe('¥12,800');
    expect(fmtVnd(1036203)).toMatch(/1\.036\.203/);
    expect(fmtJpy(null)).toBe('—');
  });
  it('uses observed VND before converting', () => {
    const r = row({ display_price: 1036203, display_currency: 'VND' });
    expect(priceIn(r, 'VND', 172)).toEqual({ value: 1036203, estimated: false });
    expect(priceIn(r, 'JPY', 172)).toBeNull();
  });
  it('converts JPY to VND only with a rate and marks it estimated', () => {
    const r = row({ price_jpy: 5000 });
    expect(priceIn(r, 'VND', null)).toBeNull();
    expect(priceIn(r, 'VND', 172)).toEqual({ value: 860000, estimated: true });
  });
  it('computes discount vs target in the target currency', () => {
    expect(discountPct(7800, 15000)).toBe(48);
    const r = row({ display_price: 900000, display_currency: 'VND', target_max_price: 1000000, target_currency: 'VND' });
    expect(rowDiscount(r, null)).toBe(10);
  });
  it('sorts by price in the display currency and by discount', () => {
    const a = row({ listing_id: 'a', display_price: 2000000, display_currency: 'VND', target_max_price: 3000000, target_currency: 'VND' });
    const b = row({ listing_id: 'b', display_price: 500000, display_currency: 'VND', target_max_price: 600000, target_currency: 'VND' });
    expect(sortRows([a, b], 'price', 'VND').map((r) => r.listing_id)).toEqual(['b', 'a']);
    expect(sortRows([b, a], 'discount', 'VND').map((r) => r.listing_id)).toEqual(['a', 'b']);
  });
  it('countdown never goes negative', () => {
    expect(secondsUntil(new Date(Date.now() - 5000).toISOString())).toBe(0);
    expect(secondsUntil(null)).toBeNull();
  });
});

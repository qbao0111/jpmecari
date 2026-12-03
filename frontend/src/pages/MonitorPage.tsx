import { useCallback, useEffect, useState } from 'react';
import { useApp } from '../App';
import { AcquisitionBanner } from '../components/AcquisitionBanner';
import { ListingList } from '../components/ListingList';
import { useNow } from '../hooks/useLive';
import { api, emptyWatch, type Currency, type ListingRow, type Watch } from '../services/api';
import { fmtAgo, fmtMs, fmtPrice, fmtTime, secondsUntil, sortRows, type SortKey } from '../services/format';
import { useT } from '../services/i18n';

function Stat({ label, value, sub, testid, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; testid?: string; tone?: 'warn' | 'bad' }) {
  return (
    <div className="card px-2.5 py-2" data-testid={testid}>
      <div className="label">{label}</div>
      <div className={`text-[15px] font-semibold num ${tone === 'bad' ? 'text-red-600' : tone === 'warn' ? 'text-amber-600' : ''}`}>{value}</div>
      {sub && <div className="text-[11px] text-zinc-500 num">{sub}</div>}
    </div>
  );
}

export function MonitorPage() {
  const t = useT();
  const { status, settings, liveTick, freshEventIds, refreshStatus, currency } = useApp();
  const now = useNow();
  const [feed, setFeed] = useState<'deals' | 'all'>('deals');
  const [sort, setSort] = useState<SortKey>('discovered');
  const [rows, setRows] = useState<ListingRow[]>([]);
  const [latestKey, setLatestKey] = useState<string | null>(null);
  const [watches, setWatches] = useState<Watch[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [list, latest, ws] = await Promise.all([
      api.listings(feed, feed === 'all' && sort === 'discount' ? 'discovered' : sort),
      api.listings('all', 'discovered', 1),
      api.watches(),
    ]);
    setRows(list);
    setLatestKey(latest[0] ? `${latest[0].marketplace}:${latest[0].listing_id}` : null);
    setWatches(ws);
  }, [feed, sort]);

  useEffect(() => {
    void load();
  }, [load, liveTick]);

  const review = async (id: number) => {
    await api.review(id);
    await Promise.all([load(), refreshStatus()]);
  };

  const scanNow = async () => {
    const r = await api.scanNow();
    const started = r.results.filter((x) => x.started).length;
    const reasons = r.results.filter((x) => !x.started).map((x) => x.reason);
    setMsg(r.results.length ? `Đã bắt đầu ${started}/${r.results.length} lượt quét${reasons.length ? ` — bỏ qua: ${[...new Set(reasons)].join(', ')}` : ''}` : 'Không có nhóm nào để quét (watch companion không quét tự động).');
    setTimeout(() => setMsg(null), 6000);
  };

  const g = status?.groups[0];
  const last = status?.last_scan;
  const lastOk = status?.last_successful_scan;
  const countdown = secondsUntil(g?.next_due, now);
  const displayed = sortRows(rows, feed === 'all' && sort === 'discount' ? 'discovered' : sort, currency, settings?.vnd_per_jpy ?? null);
  const modes = status?.data_modes ?? [];
  const searchUrls = watches.filter((w) => w.enabled).map((w) => ({ name: w.name, url: w.original_search_url }));

  return (
    <div className="space-y-3">
      <AcquisitionBanner acq={status?.acquisition} monitoring={!!status?.monitoring} now={now} />
      {modes.includes('fixture') && (
        <div className="rounded border border-violet-300 bg-violet-50 px-3 py-2 text-violet-900 dark:border-violet-800 dark:bg-violet-950/40 dark:text-violet-200" data-testid="fixture-warning">
          {t('fixtureWarning')}
        </div>
      )}
      {modes.includes('companion') && (
        <div className="rounded border border-sky-300 bg-sky-50 px-3 py-2 text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200">
          {t('companionNote')} Lô gần nhất: <b className="num">{status?.companion_last_batch ? `${fmtTime(status.companion_last_batch)} (${fmtAgo(status.companion_last_batch, now)} trước)` : 'chưa có'}</b>
        </div>
      )}
      {modes.includes('blocked') && (
        <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200" data-testid="blocked-warning">
          {t('blockedNote')}
        </div>
      )}
      {status && status.stale.length > 0 && (
        <div className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          {t('staleWarning')}: {status.stale.map((s) => `${s.group.split(':')[0]} (${s.age_s != null ? `${s.age_s}s` : 'chưa có dữ liệu'})`).join(', ')}
        </div>
      )}

      <section className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-8">
        <Stat label="Trạng thái" testid="stat-status" value={status ? t(status.overall) : '…'} sub={`${status?.counts.active_watches ?? 0} watch hoạt động`} tone={status?.overall === 'blocked' ? 'bad' : status?.overall === 'degraded' ? 'warn' : undefined} />
        <Stat label={`${t('requested')} / ${t('effective')}`} testid="stat-interval" value={g ? `${g.requested_interval_s}s / ${g.effective_interval_s}s` : '—'} sub={g && g.effective_interval_s > g.requested_interval_s ? 'bị giới hạn bởi nguồn/ngân sách' : g ? g.provider : 'không có nhóm quét tự động'} />
        <Stat label={t('nextScan')} testid="stat-countdown" value={g?.state === 'scanning' ? 'đang quét…' : countdown != null ? `${countdown}s` : '—'} sub={g?.backoff_until ? `backoff tới ${fmtTime(g.backoff_until)}` : g?.state} />
        <Stat label={`${t('lastSuccess')} (dữ liệu mới)`} value={fmtTime(lastOk?.finished_at ?? lastOk?.started_at)} sub={lastOk ? `${fmtAgo(lastOk.started_at, now)} trước` : undefined} />
        <Stat label={t('totalScans')} testid="stat-total-scans" value={status?.counts.scans_total ?? 0} sub={`hôm nay: ${status?.counts.matches_today ?? 0} deal`} />
        <Stat label={`${t('retrieved')} / ${t('newListings')}`} testid="stat-last-counts" value={last ? `${last.retrieved ?? 0} / ${last.new_count ?? 0}` : '—'} sub={last ? `${t('matched')} ${last.matched ?? 0} · ${t('duplicates')} ${last.duplicates ?? 0}` : undefined} />
        <Stat label={`${t('requestTime')} / ${t('processingTime')}`} value={last ? `${fmtMs(last.request_ms)}` : '—'} sub={last ? `xử lý ${fmtMs(last.processing_ms)}` : undefined} />
        <Stat label={`${t('failures')} · ${t('providerHealth')}`} value={g ? g.consecutive_failures : 0} sub={g?.last_error ? g.last_error.slice(0, 60) : last?.outcome ?? '—'} tone={g && g.consecutive_failures > 0 ? 'warn' : undefined} />
      </section>

      <QuickAdd onAdded={load} />

      <section className="card">
        <div className="flex flex-wrap items-center gap-2 border-b border-zinc-200 px-2 py-1.5 dark:border-zinc-800">
          <div className="flex rounded border border-zinc-300 dark:border-zinc-700" role="tablist">
            {(['deals', 'all'] as const).map((f) => (
              <button key={f} role="tab" aria-selected={feed === f} data-testid={`feed-${f}`} onClick={() => setFeed(f)} className={`px-2.5 py-1 ${feed === f ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900' : ''}`}>
                {f === 'deals' ? t('deals') : t('allListings')}
                {f === 'deals' && (status?.counts.unread ?? 0) > 0 && <span className="ml-1 rounded bg-amber-500 px-1 text-[11px] text-white num">{status?.counts.unread}</span>}
              </button>
            ))}
          </div>
          <select className="input !w-auto" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="sort" data-testid="sort">
            <option value="discovered">{t('sortDiscovered')}</option>
            <option value="price">{t('sortPrice')}</option>
            <option value="discount" disabled={feed === 'all'}>{t('sortDiscount')}</option>
          </select>
          <div className="ml-auto flex flex-wrap gap-1.5">
            {searchUrls.slice(0, 3).map((s) => (
              <a key={s.url} className="btn" href={s.url} target="_blank" rel="noopener noreferrer" title={s.url} data-testid="open-original-search">
                {t('openSearch')}: {s.name.slice(0, 18)}
              </a>
            ))}
            <button className="btn" onClick={scanNow} data-testid="scan-now">{t('scanNow')}</button>
            {feed === 'deals' && (status?.counts.unread ?? 0) > 0 && (
              <button className="btn" onClick={async () => { await api.reviewAll(); await Promise.all([load(), refreshStatus()]); }}>{t('markAllReviewed')}</button>
            )}
          </div>
        </div>
        {msg && <div className="border-b border-zinc-200 bg-zinc-50 px-3 py-1.5 text-[12px] dark:border-zinc-800 dark:bg-zinc-900">{msg}</div>}
        <ListingList rows={displayed} vndRate={settings?.vnd_per_jpy ?? null} currency={currency} fresh={freshEventIds} latestKey={latestKey} now={now} onReview={review} />
      </section>
    </div>
  );
}

function QuickAdd({ onAdded }: { onAdded: () => void }) {
  const t = useT();
  const { settings, refreshStatus, currency: displayCurrency } = useApp();
  const [url, setUrl] = useState('');
  const [minPrice, setMinPrice] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [cur, setCur] = useState<Currency>(displayCurrency);
  const [interval, setIntervalS] = useState(30);
  const [provider, setProvider] = useState<string>('');
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const prov = provider || settings?.default_provider || 'fixture';
  const rate = settings?.vnd_per_jpy ?? null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setOk(null);
    const min = minPrice === '' ? null : Number(minPrice);
    const max = maxPrice === '' ? null : Number(maxPrice);
    if (min != null && max != null && min > max) {
      setErr('Giá "từ" phải nhỏ hơn hoặc bằng giá "đến".');
      return;
    }
    try {
      const p = await api.parseUrl(url.trim());
      const userRange = min != null || max != null;
      // Range typed here wins; otherwise fall back to price_min/price_max from the URL (always JPY).
      const w = emptyWatch(prov, interval, userRange ? cur : 'JPY');
      w.name = p.suggested.name;
      w.search_url = url.trim();
      w.query = p.query;
      w.min_price = userRange ? min : p.suggested.min_price;
      w.max_price = userRange ? max : p.suggested.max_price;
      w.conditions = p.suggested.conditions;
      w.available_only = p.suggested.available_only;
      const created = await api.createWatch(w);
      await api.start();
      const needRate = w.price_currency === 'VND' && prov === 'fixture' && !rate;
      setOk(
        `Đã thêm "${created.name}" (nguồn: ${prov}). Lần quét đầu là baseline — chỉ báo tin MỚI sau đó.` +
          (p.unsupported.length ? ` Bộ lọc chưa hỗ trợ: ${p.unsupported.join(', ')}.` : '') +
          (needRate ? ' Lưu ý: dữ liệu fixture có giá JPY — hãy nhập tỷ giá trong Cài đặt để lọc theo VND.' : ''),
      );
      setUrl('');
      await refreshStatus();
      onAdded();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : String(e2));
    }
  };

  const step = cur === 'VND' ? 10000 : 100;
  return (
    <form onSubmit={submit} className="card grid grid-cols-2 items-end gap-2 px-3 py-2 md:grid-cols-[minmax(0,1fr)_86px_130px_130px_96px_150px_auto]" data-testid="quick-add">
      <div className="col-span-2 md:col-span-1">
        <label className="label" htmlFor="qa-url">{t('quickAdd')}</label>
        <input id="qa-url" className="input" placeholder={t('pasteUrl')} value={url} onChange={(e) => setUrl(e.target.value)} required />
      </div>
      <div>
        <label className="label" htmlFor="qa-cur">Đơn vị</label>
        <select id="qa-cur" className="input" value={cur} onChange={(e) => setCur(e.target.value as Currency)} data-testid="qa-currency">
          <option value="VND">₫ VND</option>
          <option value="JPY">¥ JPY</option>
        </select>
      </div>
      <div>
        <label className="label" htmlFor="qa-min">Giá từ</label>
        <input id="qa-min" className="input num" type="number" min={0} step={step} value={minPrice} onChange={(e) => setMinPrice(e.target.value)} placeholder={cur === 'VND' ? 'vd 500000' : 'vd 1000'} />
      </div>
      <div>
        <label className="label" htmlFor="qa-max">Giá đến</label>
        <input id="qa-max" className="input num" type="number" min={0} step={step} value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} placeholder={cur === 'VND' ? 'vd 1500000' : 'vd 8000'} />
      </div>
      <div>
        <label className="label" htmlFor="qa-int">{t('interval')}</label>
        <select id="qa-int" className="input" value={interval} onChange={(e) => setIntervalS(Number(e.target.value))}>
          {[30, 60, 90, 120].map((s) => <option key={s} value={s}>{s}s</option>)}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="qa-prov">{t('provider')}</label>
        <select id="qa-prov" className="input" value={prov} onChange={(e) => setProvider(e.target.value)}>
          <option value="fixture">fixture (dữ liệu mẫu)</option>
          <option value="companion">companion (trình duyệt của bạn)</option>
          <option value="searchapi">searchapi (tự động, trả phí — cần API key)</option>
          <option value="mercari">mercari (bị chặn)</option>
        </select>
      </div>
      <button className="btn btn-primary h-[28px]" type="submit" data-testid="quick-add-submit">{t('addAndStart')}</button>
      {(minPrice || maxPrice) && (
        <div className="col-span-2 text-[11px] text-zinc-500 md:col-span-7 num">
          Khoảng giá: {minPrice ? fmtPrice(Number(minPrice), cur) : 'không giới hạn'} → {maxPrice ? fmtPrice(Number(maxPrice), cur) : 'không giới hạn'}
          {rate && cur === 'VND' && ` (≈ ${minPrice ? fmtPrice(Math.round(Number(minPrice) / rate), 'JPY') : '…'} → ${maxPrice ? fmtPrice(Math.round(Number(maxPrice) / rate), 'JPY') : '…'})`}
          {rate && cur === 'JPY' && ` (≈ ${minPrice ? fmtPrice(Number(minPrice) * rate, 'VND') : '…'} → ${maxPrice ? fmtPrice(Number(maxPrice) * rate, 'VND') : '…'})`}
        </div>
      )}
      {err && <div className="col-span-2 text-[12px] text-red-600 md:col-span-7" role="alert">{err}</div>}
      {ok && <div className="col-span-2 text-[12px] text-emerald-700 md:col-span-7 dark:text-emerald-400" role="status">{ok}</div>}
    </form>
  );
}

import type { Currency, ListingRow } from '../services/api';
import { fmtAgo, fmtPrice, fmtTime, priceIn, rowDiscount } from '../services/format';
import { conditionLabel, statusLabel, useT } from '../services/i18n';

interface Props {
  rows: ListingRow[];
  vndRate: number | null;
  currency: Currency;
  fresh?: Set<number>;
  latestKey?: string | null;
  now: number;
  onReview?: (eventId: number) => void;
}

export function ListingList({ rows, vndRate, currency, fresh, latestKey, now, onReview }: Props) {
  const t = useT();
  if (!rows.length) return <div className="px-3 py-8 text-center text-zinc-500">{t('noData')}</div>;
  return (
    <div>
      <div className="hidden grid-cols-[56px_minmax(0,1fr)_120px_150px_150px_130px_120px] gap-3 border-b border-zinc-200 px-2 py-1.5 lg:grid dark:border-zinc-800">
        <span className="th !p-0" />
        <span className="th !p-0">{t('title')}</span>
        <span className="th !p-0 text-right">{t('price')}</span>
        <span className="th !p-0">{t('watches')}</span>
        <span className="th !p-0">
          {t('condition')} / {t('availability')}
        </span>
        <span className="th !p-0">{t('discovered')}</span>
        <span className="th !p-0" />
      </div>
      <ul data-testid="listing-list">
        {rows.map((r) => {
          const key = `${r.marketplace}:${r.listing_id}:${r.event_id ?? ''}:${r.kind ?? ''}`;
          const isFresh = r.event_id != null && fresh?.has(r.event_id);
          const unread = r.event_id != null && r.kind && r.kind !== 'baseline' && !r.reviewed_at;
          const other: Currency = currency === 'VND' ? 'JPY' : 'VND';
          const want = priceIn(r, currency, vndRate);
          const altRaw = priceIn(r, other, vndRate);
          // If the chosen currency can't be derived (no rate yet), show what we have as the main price.
          const main = want ?? altRaw;
          const mainCur: Currency = want ? currency : other;
          const alt = want ? altRaw : null;
          const pct = rowDiscount(r, vndRate);
          const tcur = r.target_currency ?? 'JPY';
          const isLatest = latestKey === `${r.marketplace}:${r.listing_id}`;
          return (
            <li
              key={key}
              data-testid="listing-row"
              data-listing-id={r.listing_id}
              data-unread={unread ? '1' : '0'}
              className={`grid grid-cols-[56px_minmax(0,1fr)] gap-x-3 gap-y-1 border-b border-zinc-100 px-2 py-2 lg:grid-cols-[56px_minmax(0,1fr)_120px_150px_150px_130px_120px] dark:border-zinc-800/70 ${
                unread ? 'border-l-2 border-l-amber-500 bg-amber-50/60 dark:bg-amber-950/20' : 'border-l-2 border-l-transparent'
              } ${isFresh ? 'flash' : ''}`}
            >
              <div className="row-span-2 lg:row-span-1">
                {r.thumbnail_url ? (
                  <img src={r.thumbnail_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-14 w-14 rounded object-cover" />
                ) : (
                  <div className="flex h-14 w-14 items-center justify-center rounded bg-zinc-100 text-[9px] font-semibold text-zinc-400 dark:bg-zinc-800">
                    {r.is_fixture ? 'FIXTURE' : 'no img'}
                  </div>
                )}
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1">
                  {isLatest && <span className="rounded bg-zinc-900 px-1 text-[10px] font-bold text-white dark:bg-zinc-100 dark:text-zinc-900">{t('latest')}</span>}
                  {r.kind === 'price_drop' && <span className="rounded bg-emerald-600 px-1 text-[10px] font-bold text-white">GIẢM GIÁ</span>}
                  {r.kind === 'baseline' && <span className="rounded bg-zinc-200 px-1 text-[10px] font-semibold text-zinc-600 dark:bg-zinc-700 dark:text-zinc-300">BASELINE</span>}
                  {r.is_fixture && <span className="rounded bg-violet-100 px-1 text-[10px] font-semibold text-violet-700 dark:bg-violet-950 dark:text-violet-300">FIXTURE</span>}
                </div>
                <div lang="ja" className="font-medium leading-snug break-words">{r.title}</div>
                <div className="text-[11px] text-zinc-500 num">
                  {r.marketplace} · {r.listing_id}
                </div>
              </div>
              <div className="col-start-2 lg:col-start-auto lg:text-right">
                <div className="font-semibold num" data-testid="price-main">
                  {main ? fmtPrice(main.value, mainCur) : r.display_price != null ? `${r.display_currency} ${r.display_price.toLocaleString()}` : '—'}
                  {main?.estimated && <span className="ml-1 text-[10px] font-normal text-amber-600" title="Quy đổi theo tỷ giá bạn cấu hình trong Cài đặt">≈ước tính</span>}
                </div>
                {alt && (
                  <div className="text-[11px] text-zinc-500 num" title={alt.estimated ? 'Quy đổi theo tỷ giá bạn cấu hình' : 'Giá do nguồn hiển thị'}>
                    {alt.estimated ? '≈' : ''}
                    {fmtPrice(alt.value, other)}
                  </div>
                )}
                {!want && main && <div className="text-[10px] text-amber-600">nhập tỷ giá (Cài đặt) để xem {currency}</div>}
                {r.last_price_jpy != null && r.price_jpy != null && r.last_price_jpy !== r.price_jpy && (
                  <div className="text-[11px] text-zinc-400 line-through num">{fmtPrice(r.last_price_jpy, 'JPY')}</div>
                )}
                {pct != null && <div className={`text-[11px] num ${pct >= 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-600'}`}>{pct >= 0 ? `-${pct}%` : `+${-pct}%`} vs {fmtPrice(r.target_max_price, tcur)}</div>}
              </div>
              <div className="col-start-2 text-[12px] lg:col-start-auto">{(r.watch_names ?? []).join(', ') || <span className="text-zinc-400">—</span>}</div>
              <div className="col-start-2 text-[12px] lg:col-start-auto">
                <div lang="ja">{r.condition ? conditionLabel[r.condition] : <span className="text-zinc-400">không rõ</span>}</div>
                <div className={r.status === 'sold' ? 'text-red-600' : r.status === 'on_sale' ? 'text-emerald-700 dark:text-emerald-400' : 'text-zinc-500'}>
                  {statusLabel[r.status] ?? r.status}
                </div>
              </div>
              <div className="col-start-2 text-[12px] lg:col-start-auto num">
                <div title={r.first_seen_at}>{fmtTime(r.event_created_at ?? r.first_seen_at)}</div>
                <div className="text-zinc-500">{fmtAgo(r.event_created_at ?? r.first_seen_at, now)} trước</div>
                <div className="text-[11px] text-zinc-400" title="Thời điểm đăng bán thật — nguồn hiện tại không cung cấp">
                  {t('created')}: {r.created_at_source ? fmtTime(r.created_at_source) : 'n/a'}
                </div>
              </div>
              <div className="col-start-2 flex flex-wrap items-start gap-1 lg:col-start-auto lg:justify-end">
                {r.url ? (
                  <a className="btn btn-primary" href={r.url} target="_blank" rel="noopener noreferrer" data-testid="open-listing">
                    {t('openMercari')}
                  </a>
                ) : (
                  <span className="btn opacity-50" title="Fixture listing — không có trang Mercari thật">
                    {t('openMercari')}
                  </span>
                )}
                {unread && onReview && r.event_id != null && (
                  <button className="btn" onClick={() => onReview(r.event_id!)} data-testid="mark-reviewed">
                    {t('markReviewed')}
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

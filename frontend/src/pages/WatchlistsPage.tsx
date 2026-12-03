import { useCallback, useEffect, useState } from 'react';
import { useApp } from '../App';
import { useNow } from '../hooks/useLive';
import { api, emptyWatch, toWatchIn, type Condition, type Currency, type Watch, type WatchIn } from '../services/api';
import { fmtPrice, fmtTime, secondsUntil } from '../services/format';
import { conditionLabel } from '../services/i18n';

const CONDS: Condition[] = ['new', 'like_new', 'good', 'fair', 'poor', 'bad'];
const COND_ID: Record<Condition, number> = { new: 1, like_new: 2, good: 3, fair: 4, poor: 5, bad: 6 };

export function WatchlistsPage() {
  const { liveTick, settings, refreshStatus, currency } = useApp();
  const now = useNow();
  const [watches, setWatches] = useState<Watch[]>([]);
  const [editing, setEditing] = useState<{ id: number | null; data: WatchIn } | null>(null);
  const load = useCallback(async () => setWatches(await api.watches()), []);
  useEffect(() => {
    void load();
  }, [load, liveTick]);

  const act = async (fn: () => Promise<unknown>) => {
    await fn();
    await load();
    await refreshStatus();
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <h1 className="text-[15px] font-semibold">Watchlist ({watches.length})</h1>
        <button className="btn btn-primary ml-auto" data-testid="new-watch" onClick={() => setEditing({ id: null, data: emptyWatch(settings?.default_provider ?? 'fixture', settings?.default_interval_s ?? 30, currency) })}>
          + Tạo watch
        </button>
      </div>
      {editing && (
        <WatchForm
          key={editing.id ?? 'new'}
          initial={editing.data}
          id={editing.id}
          onCancel={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await load();
            await refreshStatus();
          }}
        />
      )}
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[900px]">
          <thead className="border-b border-zinc-200 dark:border-zinc-800">
            <tr>
              <th className="th">Tên</th>
              <th className="th">Nguồn</th>
              <th className="th">Truy vấn</th>
              <th className="th">Lọc</th>
              <th className="th">Chu kỳ</th>
              <th className="th">Quét tới</th>
              <th className="th">Khớp gần nhất</th>
              <th className="th" />
            </tr>
          </thead>
          <tbody>
            {watches.map((w) => (
              <tr key={w.id} className={`border-b border-zinc-100 dark:border-zinc-800/70 ${w.enabled ? '' : 'opacity-60'}`} data-testid="watch-row">
                <td className="td font-medium">
                  {w.name}
                  {!w.enabled && <span className="ml-1 rounded bg-zinc-200 px-1 text-[10px] dark:bg-zinc-700">TẠM DỪNG</span>}
                  {!w.baseline_done && <span className="ml-1 rounded bg-sky-100 px-1 text-[10px] text-sky-800 dark:bg-sky-950 dark:text-sky-300">chờ baseline</span>}
                </td>
                <td className="td"><span className="text-[12px]">{w.provider}</span> <span className="text-[11px] text-zinc-500">({w.provider_mode})</span></td>
                <td className="td text-[12px]" lang="ja">
                  {w.query.keyword || '—'}
                  <a href={w.original_search_url} target="_blank" rel="noopener noreferrer" className="ml-1 text-emerald-700 underline dark:text-emerald-400">mở</a>
                </td>
                <td className="td text-[12px] num">
                  {w.min_price != null || w.max_price != null ? `${w.min_price != null ? fmtPrice(w.min_price, w.price_currency) : '…'} – ${w.max_price != null ? fmtPrice(w.max_price, w.price_currency) : '…'}` : 'mọi giá'}
                  {w.include_keywords.length > 0 && <div>+ {w.include_keywords.slice(0, 4).join(w.include_mode === 'all' ? ' AND ' : ' OR ')}{w.include_keywords.length > 4 ? '…' : ''}</div>}
                  {w.exclude_keywords.length > 0 && <div className="text-red-700 dark:text-red-400">− {w.exclude_keywords.slice(0, 4).join(', ')}{w.exclude_keywords.length > 4 ? '…' : ''}</div>}
                </td>
                <td className="td num text-[12px]">{w.requested_interval_s}s{w.effective_interval_s && w.effective_interval_s !== w.requested_interval_s ? ` → ${w.effective_interval_s}s` : ''}</td>
                <td className="td num text-[12px]">{w.provider === 'companion' ? 'thủ công (trình duyệt)' : w.next_scan ? `${secondsUntil(w.next_scan, now)}s` : '—'}</td>
                <td className="td text-[12px]" lang="ja">{w.latest_match ? <><div className="max-w-[220px] truncate">{w.latest_match.title}</div><div className="text-zinc-500 num">{fmtTime(w.latest_match.created_at)}</div></> : '—'}</td>
                <td className="td whitespace-nowrap text-right">
                  <button className="btn" onClick={() => setEditing({ id: w.id, data: toWatchIn(w) })} data-testid="edit-watch">Sửa</button>{' '}
                  {w.enabled ? (
                    <button className="btn" onClick={() => act(() => api.pauseWatch(w.id))}>Dừng</button>
                  ) : (
                    <button className="btn" onClick={() => act(() => api.resumeWatch(w.id))}>Tiếp tục</button>
                  )}{' '}
                  <button className="btn" onClick={() => act(() => api.duplicateWatch(w.id))}>Nhân bản</button>{' '}
                  <button className="btn btn-danger" onClick={() => confirm(`Xóa watch "${w.name}"?`) && act(() => api.deleteWatch(w.id))}>Xóa</button>
                </td>
              </tr>
            ))}
            {!watches.length && (
              <tr><td className="td py-6 text-center text-zinc-500" colSpan={8}>Chưa có watch. Dán URL tìm kiếm Mercari ở trang Giám sát hoặc bấm “Tạo watch”.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const splitKw = (s: string) => s.split(/[\n,、]/).map((x) => x.trim()).filter(Boolean);

function WatchForm({ initial, id, onCancel, onSaved }: { initial: WatchIn; id: number | null; onCancel: () => void; onSaved: () => void }) {
  const [w, setW] = useState<WatchIn>(initial);
  const [inc, setInc] = useState(initial.include_keywords.join('\n'));
  const [exc, setExc] = useState(initial.exclude_keywords.join('\n'));
  const [url, setUrl] = useState(initial.search_url ?? '');
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ evaluated: number; matched_count: number; rejected: Record<string, number> } | null>(null);
  const [presets, setPresets] = useState<Awaited<ReturnType<typeof api.presets>> | null>(null);
  useEffect(() => {
    api.presets().then(setPresets).catch(() => undefined);
  }, []);

  const set = <K extends keyof WatchIn>(k: K, v: WatchIn[K]) => setW((p) => ({ ...p, [k]: v }));
  const build = (): WatchIn => ({ ...w, include_keywords: splitKw(inc), exclude_keywords: splitKw(exc), search_url: url.trim() || null });
  const num = (v: string) => (v === '' ? null : Number(v));

  const importUrl = async () => {
    setErr(null);
    try {
      const p = await api.parseUrl(url.trim());
      setW((prev) => ({
        ...prev,
        name: prev.name || p.suggested.name,
        query: p.query,
        // Mercari URL price_min/price_max are JPY; adopt them (and JPY) only if present.
        ...(p.suggested.min_price != null || p.suggested.max_price != null
          ? { price_currency: 'JPY' as Currency, min_price: p.suggested.min_price, max_price: p.suggested.max_price }
          : {}),
        conditions: p.suggested.conditions.length ? p.suggested.conditions : prev.conditions,
        available_only: p.suggested.available_only,
      }));
      setInfo(`Nhận diện: ${Object.keys(p.recognized).join(', ') || 'không có'}${p.unsupported.length ? ` · chưa hỗ trợ: ${p.unsupported.join(', ')}` : ''}. URL không được tải về — chỉ phân tích.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      const data = build();
      if (id == null) await api.createWatch(data);
      else await api.updateWatch(id, data);
      onSaved();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : String(e2));
    }
  };

  return (
    <form onSubmit={save} className="card space-y-3 p-3" data-testid="watch-form">
      <div className="flex items-center">
        <h2 className="font-semibold">{id == null ? 'Tạo watch' : `Sửa watch #${id}`}</h2>
        <button type="button" className="btn ml-auto" onClick={onCancel}>Hủy</button>
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-[minmax(0,1fr)_auto]">
        <div>
          <label className="label" htmlFor="wf-url">URL tìm kiếm Mercari (tùy chọn)</label>
          <input id="wf-url" className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://jp.mercari.com/search?keyword=..." />
        </div>
        <button type="button" className="btn self-end" onClick={importUrl} disabled={!url.trim()}>Nhập từ URL</button>
      </div>
      {info && <div className="text-[12px] text-zinc-600 dark:text-zinc-400">{info}</div>}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-7">
        <div className="col-span-2">
          <label className="label" htmlFor="wf-name">Tên hiển thị</label>
          <input id="wf-name" className="input" value={w.name} onChange={(e) => set('name', e.target.value)} required maxLength={80} />
        </div>
        <div>
          <label className="label" htmlFor="wf-provider">Nguồn</label>
          <select id="wf-provider" className="input" value={w.provider} onChange={(e) => set('provider', e.target.value)}>
            <option value="fixture">fixture</option>
            <option value="companion">companion</option>
            <option value="searchapi">searchapi</option>
            <option value="mercari">mercari (bị chặn)</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="wf-kw">Từ khóa tìm (truy vấn)</label>
          <input id="wf-kw" className="input" lang="ja" value={w.query.keyword} onChange={(e) => set('query', { ...w.query, keyword: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="wf-cur">Đơn vị giá</label>
          <select id="wf-cur" className="input" value={w.price_currency} onChange={(e) => set('price_currency', e.target.value as Currency)}>
            <option value="VND">₫ VND</option>
            <option value="JPY">¥ JPY</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="wf-min">Giá từ ({w.price_currency})</label>
          <input id="wf-min" className="input num" type="number" min={0} value={w.min_price ?? ''} onChange={(e) => set('min_price', num(e.target.value))} />
        </div>
        <div>
          <label className="label" htmlFor="wf-max">Giá đến ({w.price_currency})</label>
          <input id="wf-max" className="input num" type="number" min={0} value={w.max_price ?? ''} onChange={(e) => set('max_price', num(e.target.value))} />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        <div>
          <div className="flex items-end gap-2">
            <label className="label" htmlFor="wf-inc">Từ khóa bắt buộc (mỗi dòng 1 từ, khớp trong tiêu đề)</label>
            <select className="input !w-auto ml-auto" value={w.include_mode} onChange={(e) => set('include_mode', e.target.value as 'any' | 'all')} aria-label="include mode">
              <option value="any">khớp BẤT KỲ (OR)</option>
              <option value="all">khớp TẤT CẢ (AND)</option>
            </select>
          </div>
          <textarea id="wf-inc" className="input h-24 font-mono" lang="ja" value={inc} onChange={(e) => setInc(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="wf-exc">Từ khóa loại trừ (tùy chọn)</label>
          <textarea id="wf-exc" className="input h-24 font-mono" lang="ja" value={exc} onChange={(e) => setExc(e.target.value)} />
        </div>
      </div>
      {presets && (
        <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
          <span className="text-zinc-500">Preset máy ảnh:</span>
          {Object.entries(presets.camera).map(([k, p]) => (
            <button type="button" key={k} className="btn" onClick={() => { setInc(p.include_keywords.join('\n')); setExc(p.exclude_keywords.join('\n')); set('include_mode', p.include_mode); }}>
              {p.label}
            </button>
          ))}
          <button type="button" className="btn" onClick={() => setExc('')}>Bỏ loại trừ</button>
        </div>
      )}
      <div>
        <span className="label">Tình trạng cho phép (trống = tất cả)</span>
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {CONDS.map((c) => (
            <label key={c} className="flex items-center gap-1 text-[12px]" lang="ja">
              <input type="checkbox" checked={w.conditions.includes(c)} onChange={(e) => {
                const next = e.target.checked ? [...w.conditions, c] : w.conditions.filter((x) => x !== c);
                setW((p) => ({ ...p, conditions: next, query: { ...p.query, condition_ids: p.query.condition_ids.length ? next.map((x) => COND_ID[x]) : p.query.condition_ids } }));
              }} />
              {conditionLabel[c]}
            </label>
          ))}
          <label className="flex items-center gap-1 text-[12px]"><input type="checkbox" checked={w.allow_unknown_condition} onChange={(e) => set('allow_unknown_condition', e.target.checked)} /> chấp nhận tình trạng không rõ</label>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-4 text-[12px]">
        <label className="flex items-center gap-1"><input type="checkbox" checked={w.available_only} onChange={(e) => set('available_only', e.target.checked)} /> chỉ hàng đang bán</label>
        <label className="flex items-center gap-1" title="Loại tin bán riêng sạc, pin, bao da, miếng dán, hộp… dù tiêu đề có tên máy. Tin máy ảnh 'kèm sạc/pin' vẫn giữ."><input type="checkbox" data-testid="wf-exclude-accessories" checked={w.exclude_accessories ?? true} onChange={(e) => set('exclude_accessories', e.target.checked)} /> chặn phụ kiện (sạc, pin, case…)</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={w.notify} onChange={(e) => set('notify', e.target.checked)} /> báo deal mới</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={w.notify_price_drop} onChange={(e) => set('notify_price_drop', e.target.checked)} /> báo giảm giá qua ngưỡng</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={w.enabled} onChange={(e) => set('enabled', e.target.checked)} /> bật</label>
        <span className="flex items-center gap-3 rounded border border-sky-200 px-2 py-1 dark:border-sky-900" title="Công tắc Telegram chung trong Cài đặt có quyền cao hơn">
          <label className="flex items-center gap-1"><input type="checkbox" data-testid="wf-tg" checked={w.telegram_enabled ?? true} onChange={(e) => set('telegram_enabled', e.target.checked)} /> Telegram</label>
          <label className="flex items-center gap-1"><input type="checkbox" disabled={!(w.telegram_enabled ?? true)} checked={w.telegram_new ?? true} onChange={(e) => set('telegram_new', e.target.checked)} /> deal mới</label>
          <label className="flex items-center gap-1"><input type="checkbox" disabled={!(w.telegram_enabled ?? true)} checked={w.telegram_price_drop ?? true} onChange={(e) => set('telegram_price_drop', e.target.checked)} /> giảm giá</label>
        </span>
        <div>
          <label className="label" htmlFor="wf-int">Chu kỳ yêu cầu (s)</label>
          <input id="wf-int" className="input num !w-24" type="number" min={5} max={3600} value={w.requested_interval_s} onChange={(e) => set('requested_interval_s', Number(e.target.value))} />
        </div>
        <div>
          <label className="label" htmlFor="wf-pri">Ưu tiên (0–10)</label>
          <input id="wf-pri" className="input num !w-20" type="number" min={0} max={10} value={w.priority} onChange={(e) => set('priority', Number(e.target.value))} />
        </div>
      </div>
      {err && <div className="text-[12px] text-red-600" role="alert">{err}</div>}
      {preview && (
        <div className="rounded bg-zinc-100 px-2 py-1.5 text-[12px] dark:bg-zinc-800" data-testid="preview-result">
          Xem trước trên {preview.evaluated} tin đã lưu: <b>{preview.matched_count}</b> khớp.
          {Object.keys(preview.rejected).length > 0 && <> Bị loại: {Object.entries(preview.rejected).map(([k, v]) => `${k === 'accessory' ? 'phụ kiện' : k}=${v}`).join(', ')}</>}
        </div>
      )}
      <div className="flex gap-2">
        <button type="submit" className="btn btn-primary" data-testid="save-watch">Lưu</button>
        <button type="button" className="btn" onClick={async () => { try { setPreview(await api.preview(build())); } catch (e) { setErr(String(e)); } }}>Xem trước quy tắc</button>
      </div>
    </form>
  );
}

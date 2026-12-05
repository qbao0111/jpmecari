import { Fragment, useCallback, useEffect, useState } from 'react';
import { useApp } from '../App';
import { api, toWatchIn, type ListingRow, type Metrics, type ScanRow, type Stat } from '../services/api';
import { fmtJpy, fmtMs, fmtTime } from '../services/format';

function Row({ name, s, unit, note }: { name: string; s: Stat; unit: 'ms' | 's'; note?: string }) {
  const f = (v: number | null) => (v == null ? '—' : unit === 'ms' ? fmtMs(v) : `${v.toFixed(1)} s`);
  return (
    <tr className="border-b border-zinc-100 dark:border-zinc-800/70">
      <td className="td">{name}{note && <div className="text-[11px] text-zinc-500">{note}</div>}</td>
      <td className="td text-right num">{s.n}</td>
      <td className="td text-right num">{f(s.p50)}</td>
      <td className="td text-right num">{f(s.p95)}</td>
      <td className="td text-right num">{f(s.max)}</td>
    </tr>
  );
}

export function BenchmarkPage() {
  const { liveTick, refreshStatus } = useApp();
  const [hours, setHours] = useState(24);
  const [m, setM] = useState<Metrics | null>(null);
  const [scans, setScans] = useState<ScanRow[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [items, setItems] = useState<(ListingRow & { position: number; is_new: number; observed_price: number | null; same_as_scan?: number })[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [mm, ss] = await Promise.all([api.metrics(hours), api.scans(200)]);
    setM(mm);
    setScans(ss);
  }, [hours]);
  useEffect(() => {
    void load();
  }, [load, liveTick]);

  const setInterval_ = async (s: number) => {
    const ws = (await api.watches()).filter((w) => w.enabled && w.provider !== 'companion');
    await Promise.all(ws.map((w) => api.updateWatch(w.id, { ...toWatchIn(w), requested_interval_s: s })));
    setMsg(`Đặt chu kỳ yêu cầu ${s}s cho ${ws.length} watch. Chu kỳ thực tế vẫn bị giới hạn bởi nguồn và ngân sách request.`);
    await refreshStatus();
  };

  const toggle = async (id: number) => {
    if (open === id) return setOpen(null);
    setOpen(id);
    setItems(await api.scanItems(id));
  };

  return (
    <div className="space-y-3">
      <div className="card flex flex-wrap items-center gap-2 px-3 py-2">
        <span className="label !mb-0">Chu kỳ benchmark (yêu cầu):</span>
        {[30, 60, 90, 120].map((s) => (
          <button key={s} className="btn" onClick={() => setInterval_(s)} data-testid={`bench-${s}`}>{s}s</button>
        ))}
        <span className="label !mb-0 ml-4">Cửa sổ:</span>
        <select className="input !w-auto" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
          <option value={1}>1 giờ</option>
          <option value={6}>6 giờ</option>
          <option value={24}>24 giờ</option>
          <option value={168}>7 ngày</option>
        </select>
        <div className="ml-auto flex gap-1.5">
          <a className="btn" href="/api/scans.csv" download data-testid="export-scans">Xuất CSV lịch sử quét</a>
          <a className="btn" href={`/api/metrics.csv?hours=${hours}`} download>Xuất CSV benchmark</a>
        </div>
        {msg && <div className="w-full text-[12px] text-zinc-600 dark:text-zinc-400">{msg}</div>}
      </div>

      {m && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="card overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-zinc-200 dark:border-zinc-800">
                <tr><th className="th">Chỉ số (đo thực tế)</th><th className="th text-right">n</th><th className="th text-right">P50</th><th className="th text-right">P95</th><th className="th text-right">Max</th></tr>
              </thead>
              <tbody>
                <Row name="Thời gian request tới nguồn" s={m.request_ms} unit="ms" />
                <Row name="Xử lý nội bộ (chuẩn hóa + khớp + lưu)" s={m.processing_ms} unit="ms" />
                <Row name="Độ trễ scheduler (bắt đầu − dự kiến)" s={m.scheduler_delay_ms} unit="ms" />
                <Row name="Chu kỳ thực tế giữa 2 lần quét" s={m.effective_interval_s} unit="s" note="Companion: = nhịp bạn tải lại trang" />
                <Row name="Phát hiện → gửi cảnh báo" s={m.discovery_to_alert_ms} unit="ms" />
                <Row name="Bắt đầu quét → gửi cảnh báo" s={m.scan_start_to_alert_ms} unit="ms" />
                <Row name="Khoảng cách giữa 2 snapshot MỚI từ nguồn" s={m.fresh_snapshot_interval_s ?? { n: 0, p50: null, p95: null, max: null }} unit="s" note="Độ tươi thực của dữ liệu (không tính lượt xử lý không có dữ liệu mới)" />
                {m.telegram && <>
                  <Row name="Telegram: phát hiện → vào hàng đợi" s={m.telegram.queue_ms} unit="ms" note="Mục tiêu < 100 ms" />
                  <Row name="Telegram: hàng đợi → Telegram nhận" s={m.telegram.delivery_ms} unit="ms" note="Phụ thuộc mạng và API Telegram" />
                  <Row name="Telegram: phát hiện → Telegram nhận" s={m.telegram.total_ms} unit="ms" />
                </>}
                <Row name="Đăng bán → phát hiện (thời điểm đăng do nguồn cung cấp)" s={m.creation_to_discovery_s ?? { n: 0, p50: null, p95: null, max: null }} unit="s" note="Chỉ có với nguồn trả về created_at (SearchApi)" />
              </tbody>
            </table>
          </div>
          <div className="card space-y-1 p-3 text-[12px] num">
            <div className="flex justify-between"><span>Tổng lượt quét</span><b>{m.scans_total}</b></div>
            <div className="flex justify-between"><span>Thành công / lỗi</span><b>{m.scans_ok} / {m.scans_failed}</b></div>
            <div className="flex justify-between"><span>Tỉ lệ lỗi</span><b>{m.error_rate == null ? '—' : `${(m.error_rate * 100).toFixed(1)}%`}</b></div>
            <div className="flex justify-between"><span>Quét Mercari thật có dữ liệu mới</span><b data-testid="marketplace-scans">{m.marketplace_scans_ok ?? 0}</b></div>
            <div className="flex justify-between"><span>…trong đó tự động (không cần người)</span><b data-testid="autonomous-scans">{m.autonomous_scans_ok ?? 0}</b></div>
            <div className="flex justify-between"><span>Lượt dữ liệu mẫu (fixture)</span><b>{m.synthetic_scans_ok ?? 0}</b></div>
            <div className="flex justify-between"><span>Lô trùng snapshot cũ (không tính là quét)</span><b>{m.no_new_snapshot ?? 0}</b></div>
            <div className="flex justify-between"><span>Lượt quét giờ qua</span><b>{m.scans_last_hour}</b></div>
            <div className="flex justify-between"><span>Cảnh báo đã gửi</span><b>{m.alerts_sent}</b></div>
            <div className="flex justify-between"><span>…khi không mở dashboard</span><b>{m.alerts_without_dashboard}</b></div>
            <div className="flex justify-between"><span>Sự kiện rate-limit</span><b>{m.rate_limit_events}</b></div>
            {m.telegram && <>
              <div className="flex justify-between pt-1"><span>Telegram đã gửi (ảnh / chữ)</span><b data-testid="tg-sent">{m.telegram.sent} ({m.telegram.photo} / {m.telegram.text})</b></div>
              <div className="flex justify-between"><span>Telegram thất bại / không rõ</span><b>{m.telegram.failed} / {m.telegram.unknown}</b></div>
              <div className="flex justify-between"><span>Telegram đang chờ / quá hạn / huỷ</span><b>{m.telegram.pending} / {m.telegram.expired} / {m.telegram.cancelled}</b></div>
              <div className="flex justify-between"><span>Trùng lặp đã chặn (từ lúc khởi động)</span><b>{m.telegram.duplicates_prevented}</b></div>
            </>}
            <div className="flex justify-between"><span>RAM tiến trình</span><b>{m.memory_rss_mb == null ? '—' : `${m.memory_rss_mb} MB`}</b></div>
            <div className="pt-1 text-zinc-500">Đăng bán → phát hiện: chỉ đo được khi nguồn trả về thời điểm đăng (SearchApi); companion và fixture không có. “Phát hiện lúc” là lúc ứng dụng thấy tin lần đầu, KHÔNG phải lúc đăng.</div>
          </div>
        </div>
      )}

      <div className="card overflow-x-auto">
        <table className="w-full min-w-[1000px] text-[12px]" data-testid="scan-table">
          <thead className="border-b border-zinc-200 dark:border-zinc-800">
            <tr>
              {['#', 'Nguồn', 'Kích hoạt', 'Dự kiến', 'Bắt đầu', 'Xong', 'Request', 'Xử lý', 'HTTP', 'Lấy', 'Mới', 'Khớp', 'Deal', 'Trùng', 'Cảnh báo', 'Kết quả'].map((h) => <th key={h} className="th">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {scans.map((s) => (
              <Fragment key={s.id}>
                <tr className="cursor-pointer border-b border-zinc-100 hover:bg-zinc-50 dark:border-zinc-800/70 dark:hover:bg-zinc-800/50 num" onClick={() => toggle(s.id)}>
                  <td className="td">{s.id}</td>
                  <td className="td">{s.provider}</td>
                  <td className="td">{s.trigger}</td>
                  <td className="td">{fmtTime(s.scheduled_at)}</td>
                  <td className="td">{fmtTime(s.started_at)}</td>
                  <td className="td">{fmtTime(s.finished_at)}</td>
                  <td className="td">{fmtMs(s.request_ms)}</td>
                  <td className="td">{fmtMs(s.processing_ms)}</td>
                  <td className="td">{s.http_status ?? '—'}</td>
                  <td className="td">{s.retrieved ?? '—'}</td>
                  <td className="td">{s.new_count ?? '—'}</td>
                  <td className="td">{s.matched ?? '—'}</td>
                  <td className="td font-semibold">{s.new_deals ?? '—'}</td>
                  <td className="td">{s.duplicates ?? '—'}</td>
                  <td className="td">{fmtTime(s.alert_dispatched_at)}</td>
                  <td className={`td ${s.outcome === 'ok' ? 'text-emerald-700 dark:text-emerald-400' : s.outcome === 'no_new_snapshot' ? 'text-zinc-500' : 'text-red-600'}`} title={s.outcome === 'no_new_snapshot' ? 'Trang Mercari giống hệt lần trước: không có tin mới, không tính là một lượt quét. Không phải lỗi.' : s.error ?? ''}>{s.outcome === 'no_new_snapshot' ? 'không đổi' : s.outcome ?? '…'}{s.error ? ` — ${s.error.slice(0, 40)}` : ''}</td>
                </tr>
                {open === s.id && (
                  <tr className="bg-zinc-50 dark:bg-zinc-900/60">
                    <td colSpan={16} className="px-3 py-2">
                      <div className="mb-1 font-medium">Ảnh chụp kết quả (thứ tự nguồn trả về) — {items.length} tin</div>
                      {items[0]?.same_as_scan != null && <div className="mb-1 text-[12px] text-zinc-500">Trang giống hệt lượt #{items[0].same_as_scan} nên không lưu lại — đang hiển thị ảnh chụp của lượt đó. Không có tin mới.</div>}
                      {!items.length && s.outcome === 'no_new_snapshot' && <div className="mb-1 text-[12px] text-zinc-500">Trang giống hệt lần trước nên không lưu lại (không có tin mới).</div>}
                      <ol className="max-h-72 space-y-0.5 overflow-y-auto">
                        {items.map((it) => (
                          <li key={it.position} className="flex gap-2">
                            <span className="w-6 text-right text-zinc-400">{it.position + 1}</span>
                            {it.is_new ? <span className="rounded bg-amber-500 px-1 text-[10px] text-white">MỚI</span> : <span className="w-[30px]" />}
                            <span className="w-20 text-right">{fmtJpy(it.observed_price)}</span>
                            <span lang="ja" className="truncate">{it.title ?? `${it.marketplace}:${it.listing_id} (đã xóa)`}</span>
                          </li>
                        ))}
                      </ol>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {!scans.length && <tr><td colSpan={16} className="td py-6 text-center text-zinc-500">Chưa có lượt quét.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

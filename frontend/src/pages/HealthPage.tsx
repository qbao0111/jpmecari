import { useCallback, useEffect, useState } from 'react';
import { useApp } from '../App';
import { useNow } from '../hooks/useLive';
import { api, type ProviderInfo, type ScanRow, type TelegramStatus } from '../services/api';
import { fmtAgo, fmtTime } from '../services/format';

export function HealthPage() {
  const { status, liveTick, refreshStatus } = useApp();
  const now = useNow();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [logs, setLogs] = useState<{ records: Record<string, unknown>[]; rate_limit_events: ScanRow[] }>({ records: [], rate_limit_events: [] });
  const [tg, setTg] = useState<TelegramStatus | null>(null);
  const load = useCallback(async () => {
    const [p, l, t] = await Promise.all([api.providers(), api.logs(), api.telegram()]);
    setProviders(p);
    setLogs(l);
    setTg(t);
  }, []);
  useEffect(() => {
    void load();
  }, [load, liveTick]);

  return (
    <div className="space-y-3">
      <section className="card overflow-x-auto">
        <table className="w-full min-w-[800px] text-[12px]" data-testid="provider-table">
          <thead className="border-b border-zinc-200 dark:border-zinc-800">
            <tr><th className="th">Nguồn</th><th className="th">Chế độ</th><th className="th">Thu thập</th><th className="th">Cần người</th><th className="th">Snapshot mới gần nhất</th><th className="th">Sức khỏe</th><th className="th">Chu kỳ tối thiểu</th><th className="th">Trường dữ liệu</th><th className="th">Mô tả</th><th className="th" /></tr>
          </thead>
          <tbody>
            {providers.map((p) => (
              <tr key={p.name} className="border-b border-zinc-100 dark:border-zinc-800/70" data-testid={`provider-${p.name}`}>
                <td className="td font-medium">{p.label}</td>
                <td className="td uppercase">{p.mode}</td>
                <td className="td">{p.acquisition ?? '—'}</td>
                <td className={`td ${p.requires_human_interaction ? 'font-semibold text-amber-700 dark:text-amber-400' : ''}`}>{p.requires_human_interaction ? 'có' : 'không'}</td>
                <td className="td num">{(() => { const a = status?.acquisition?.providers.find((x) => x.provider === p.name); return a?.last_fresh_snapshot_at ? `${fmtTime(a.last_fresh_snapshot_at)} (${fmtAgo(a.last_fresh_snapshot_at, now)})${a.receiving_fresh_data ? '' : ' · cũ'}` : '—'; })()}</td>
                <td className={`td ${p.health.ok ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-600'}`}>{p.health.status}{p.paused ? ` · tạm dừng: ${p.paused}` : ''}</td>
                <td className="td num">{p.supports_polling ? `${p.min_interval_s}s` : 'không quét tự động'}</td>
                <td className="td">{p.fields.join(', ') || '—'}{!p.creation_timestamp && <div className="text-zinc-500">không có thời điểm đăng</div>}</td>
                <td className="td max-w-[420px]">{p.description}</td>
                <td className="td">{p.paused && <button className="btn" onClick={async () => { await api.resumeProvider(p.name); await load(); await refreshStatus(); }}>Tiếp tục</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card overflow-x-auto">
        <div className="px-3 pt-2 font-semibold">Worker / nhóm quét</div>
        <table className="w-full min-w-[800px] text-[12px]">
          <thead className="border-b border-zinc-200 dark:border-zinc-800">
            <tr>{['Nhóm', 'Trạng thái', 'Yêu cầu', 'Thực tế', 'Bắt đầu gần nhất', 'Thành công gần nhất', 'Lỗi liên tiếp', 'Hoãn do ngân sách', 'Lỗi cuối'].map((h) => <th key={h} className="th">{h}</th>)}</tr>
          </thead>
          <tbody>
            {status?.groups.map((g) => (
              <tr key={g.key} className="border-b border-zinc-100 dark:border-zinc-800/70 num">
                <td className="td">{g.key}</td>
                <td className="td">{g.state}</td>
                <td className="td">{g.requested_interval_s}s</td>
                <td className="td">{g.effective_interval_s}s</td>
                <td className="td">{fmtTime(g.last_started)}</td>
                <td className="td">{fmtTime(g.last_success)} {g.last_success && <span className="text-zinc-500">({fmtAgo(g.last_success, now)})</span>}</td>
                <td className="td">{g.consecutive_failures}</td>
                <td className="td">{g.budget_deferred}</td>
                <td className="td text-red-600">{g.last_error ?? g.blocked_reason ?? ''}</td>
              </tr>
            ))}
            {!status?.groups.length && <tr><td colSpan={9} className="td py-4 text-center text-zinc-500">Không có nhóm quét tự động (watch companion được cập nhật từ trình duyệt).</td></tr>}
          </tbody>
        </table>
        <div className="px-3 py-2 text-[12px] text-zinc-500">
          Telegram: <b data-testid="health-telegram">{tg ? (tg.active ? (tg.blocked_reason ? `dừng — ${tg.blocked_reason}` : 'hoạt động') : 'tắt') : '…'}</b>
          {tg?.active && <> (chờ {tg.pending} · lỗi {tg.failed} · gửi gần nhất {tg.last_sent_at ? `${fmtAgo(tg.last_sent_at, now)} trước` : '—'})</>} ·{' '}
          Tab dashboard đang kết nối: {status?.dashboard_clients ?? 0} · Lô companion gần nhất: {fmtTime(status?.companion_last_batch)} · Cảnh báo dữ liệu cũ: {status?.stale.length ? status.stale.map((s) => s.group).join(', ') : 'không'}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <section className="card">
          <div className="px-3 pt-2 font-semibold">Lỗi quét gần đây / rate-limit</div>
          <ul className="max-h-80 overflow-y-auto px-3 py-2 text-[12px] num">
            {[...(status?.recent_errors ?? [])].map((e) => (
              <li key={e.id} className="border-b border-zinc-100 py-1 dark:border-zinc-800/70">
                <b>#{e.id}</b> {fmtTime(e.started_at)} · {e.outcome} {e.http_status ? `HTTP ${e.http_status}` : ''} — {e.error}
              </li>
            ))}
            {!status?.recent_errors.length && <li className="text-zinc-500">Không có lỗi.</li>}
          </ul>
        </section>
        <section className="card">
          <div className="px-3 pt-2 font-semibold">Nhật ký (WARNING trở lên, đã che bí mật)</div>
          <ul className="max-h-80 overflow-y-auto px-3 py-2 font-mono text-[11px]" data-testid="log-records">
            {logs.records.map((r, i) => (
              <li key={i} className="border-b border-zinc-100 py-0.5 dark:border-zinc-800/70">
                {String(r.ts)} {String(r.level)} {String(r.logger)}: {String(r.msg)} {r.error ? `— ${String(r.error)}` : ''}
              </li>
            ))}
            {!logs.records.length && <li className="text-zinc-500">Trống.</li>}
          </ul>
        </section>
      </div>
    </div>
  );
}

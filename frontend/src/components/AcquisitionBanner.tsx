import type { Acquisition } from '../services/api';
import { fmtAgo, fmtTime } from '../services/format';

const ACQ_LABEL: Record<string, string> = {
  autonomous: 'TỰ ĐỘNG',
  manual: 'THỦ CÔNG',
  synthetic: 'DỮ LIỆU MẪU',
  none: 'KHÔNG CÓ NGUỒN',
};

/** Answers the key question: is fresh marketplace data arriving WITHOUT a human? */
export function AcquisitionBanner({ acq, monitoring, now }: { acq?: Acquisition; monitoring: boolean; now: number }) {
  if (!acq) return null;
  const ok = acq.autonomous_receiving;
  const tone = ok
    ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
    : 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200';
  let headline: string;
  if (ok) headline = 'Đang giám sát TỰ ĐỘNG — dữ liệu mới đang về, không cần bạn thao tác.';
  else if (!acq.autonomous_configured)
    headline = acq.synthetic_only
      ? 'Chưa có nguồn tự động: chỉ đang chạy dữ liệu mẫu (không phải Mercari thật).'
      : 'Chưa có nguồn tự động: chế độ hiện tại cần bạn tự tải lại trang Mercari (giám sát thủ công).';
  else if (!monitoring) headline = 'Nguồn tự động đã cấu hình nhưng giám sát đang tạm dừng.';
  else headline = 'CẢNH BÁO: nguồn tự động KHÔNG còn gửi dữ liệu. Xem trang Sức khỏe.';

  return (
    <div className={`rounded border px-3 py-2 ${tone}`} data-testid="acquisition-banner" data-autonomous={ok ? 'yes' : 'no'}>
      <div className="font-semibold">{headline}</div>
      <ul className="mt-1 space-y-0.5 text-[12px]">
        {acq.providers.map((p) => (
          <li key={p.provider} data-testid={`acq-${p.provider}`}>
            <b>{p.label}</b> · {ACQ_LABEL[p.acquisition] ?? p.acquisition} · cần người thao tác:{' '}
            <b>{p.requires_human_interaction ? 'CÓ' : 'không'}</b>
            {p.last_batch_at && <> · nhận gần nhất: <b className="num">{fmtAgo(p.last_batch_at, now)} trước</b></>}
            {' '}· trang có thay đổi gần nhất:{' '}
            <b className="num">
              {p.last_fresh_snapshot_at ? `${fmtTime(p.last_fresh_snapshot_at)} (${fmtAgo(p.last_fresh_snapshot_at, now)} trước)` : 'chưa có'}
            </b>
            {p.expected_interval_s != null && <span className="num"> · kỳ vọng mỗi {p.expected_interval_s}s</span>}
            {!p.receiving_fresh_data && monitoring && p.acquisition !== 'none' && <span className="font-semibold"> · không nhận được dữ liệu</span>}
          </li>
        ))}
        {!acq.providers.length && <li>Chưa có watch nào đang bật.</li>}
      </ul>
    </div>
  );
}

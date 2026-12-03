import { useEffect, useState } from 'react';
import { useApp } from '../App';
import { api, type Settings } from '../services/api';
import { beep, notificationSupport, requestNotificationPermission } from '../services/alerts';
import { useT } from '../services/i18n';

export function SettingsPage() {
  const t = useT();
  const { settings, setSettings, prefs, setPrefs } = useApp();
  const [form, setForm] = useState<Settings | null>(settings);
  const [perm, setPerm] = useState(notificationSupport());
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setForm(settings), [settings]);

  if (!form) return <div>…</div>;
  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setForm({ ...form, [k]: v });

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      const s = await api.saveSettings({
        default_provider: form.default_provider,
        default_interval_s: form.default_interval_s,
        request_budget_per_hour: form.request_budget_per_hour,
        request_timeout_s: form.request_timeout_s,
        vnd_per_jpy: form.vnd_per_jpy,
        retention_days: form.retention_days,
        stale_after_s: form.stale_after_s,
      });
      setSettings({ ...form, ...s });
      setMsg('Đã lưu.');
      setTimeout(() => setMsg(null), 3000);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : String(e2));
    }
  };

  const testAlert = async () => {
    if (prefs.sound) beep(); // user gesture unlocks audio
    const r = await api.testAlert();
    setMsg(`Đã gửi thông báo thử tới ${r.delivered_to_dashboards} tab dashboard.`);
  };

  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <section className="card space-y-2 p-3">
        <h2 className="font-semibold">Cảnh báo cục bộ</h2>
        <label className="flex items-center gap-2"><input type="checkbox" data-testid="pref-sound" checked={prefs.sound} onChange={(e) => setPrefs({ ...prefs, sound: e.target.checked })} /> {t('sound')}</label>
        <label className="flex items-center gap-2"><input type="checkbox" data-testid="pref-desktop" checked={prefs.desktop} onChange={(e) => setPrefs({ ...prefs, desktop: e.target.checked })} /> {t('desktop')}</label>
        <div className="text-[12px]">
          Quyền thông báo trình duyệt: <b data-testid="notif-permission">{perm}</b>{' '}
          {perm !== 'granted' && perm !== 'unsupported' && (
            <button className="btn ml-1" onClick={async () => setPerm(await requestNotificationPermission())}>Cấp quyền</button>
          )}
          {perm === 'denied' && <div className="text-amber-700">Bạn đã chặn thông báo. Mở biểu tượng ổ khóa cạnh thanh địa chỉ → Notifications → Allow.</div>}
        </div>
        <button className="btn btn-primary" onClick={testAlert} data-testid="test-alert">{t('testAlert')}</button>
        <p className="text-[12px] text-zinc-500">
          Thông báo desktop và âm thanh chỉ hoạt động khi có ít nhất một tab dashboard đang mở (có thể để ở nền). Nếu đóng tab, backend vẫn giám sát và lưu deal; khi mở lại dashboard bạn sẽ thấy các deal chưa xem.
          Trình duyệt chỉ phát âm thanh sau khi bạn đã tương tác với trang (bấm bất kỳ nút nào).
        </p>
      </section>

      <form onSubmit={save} className="card space-y-2 p-3">
        <h2 className="font-semibold">Giám sát & nguồn dữ liệu</h2>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="label" htmlFor="s-prov">Nguồn mặc định cho watch mới</label>
            <select id="s-prov" className="input" value={form.default_provider} onChange={(e) => set('default_provider', e.target.value)}>
              <option value="fixture">fixture</option>
              <option value="companion">companion</option>
              <option value="searchapi">searchapi</option>
              <option value="mercari">mercari (bị chặn)</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="s-int">Chu kỳ mặc định (s)</label>
            <input id="s-int" className="input num" type="number" min={5} max={3600} value={form.default_interval_s} onChange={(e) => set('default_interval_s', Number(e.target.value))} />
          </div>
          <div>
            <label className="label" htmlFor="s-budget">Ngân sách request / giờ (toàn cục)</label>
            <input id="s-budget" className="input num" type="number" min={1} max={3600} value={form.request_budget_per_hour} onChange={(e) => set('request_budget_per_hour', Number(e.target.value))} />
          </div>
          <div>
            <label className="label" htmlFor="s-timeout">Timeout request (s)</label>
            <input id="s-timeout" className="input num" type="number" min={1} max={120} value={form.request_timeout_s} onChange={(e) => set('request_timeout_s', Number(e.target.value))} />
          </div>
          <div>
            <label className="label" htmlFor="s-rate">Tỷ giá VND / 1 JPY (tùy chọn)</label>
            <input id="s-rate" className="input num" type="number" step="0.01" min={0} value={form.vnd_per_jpy ?? ''} onChange={(e) => set('vnd_per_jpy', e.target.value === '' ? null : Number(e.target.value))} placeholder="vd 172" />
          </div>
          <div>
            <label className="label" htmlFor="s-stale">Cảnh báo dữ liệu cũ sau (s)</label>
            <input id="s-stale" className="input num" type="number" min={30} value={form.stale_after_s} onChange={(e) => set('stale_after_s', Number(e.target.value))} />
          </div>
          <div>
            <label className="label" htmlFor="s-ret">Giữ dữ liệu (ngày)</label>
            <input id="s-ret" className="input num" type="number" min={1} max={365} value={form.retention_days} onChange={(e) => set('retention_days', Number(e.target.value))} />
          </div>
        </div>
        <p className="text-[12px] text-zinc-500">Tỷ giá dùng để ước tính VND từ JPY, và ước tính JPY khi Mercari hiển thị giá bằng VND (giá trị ước tính luôn được đánh dấu “≈ước tính”).</p>
        {err && <div className="text-[12px] text-red-600" role="alert">{err}</div>}
        {msg && <div className="text-[12px] text-emerald-700 dark:text-emerald-400">{msg}</div>}
        <button className="btn btn-primary" type="submit" data-testid="save-settings">Lưu cài đặt</button>
      </form>

      <section className="card space-y-2 p-3 lg:col-span-2">
        <h2 className="font-semibold">Companion trình duyệt (dữ liệu thật, do bạn tự mở trang)</h2>
        <ol className="list-decimal space-y-1 pl-5 text-[12px]">
          <li>Cài tiện ích <b>Tampermonkey</b> hoặc <b>Violentmonkey</b> cho Chrome/Edge.</li>
          <li>Bấm <a className="text-emerald-700 underline dark:text-emerald-400" href="/api/companion/mercari-hunter.user.js" target="_blank" rel="noopener">cài userscript Mercari Hunter</a> (chứa mã bí mật cục bộ — đừng chia sẻ file này).</li>
          <li>Tạo watch với nguồn <b>companion</b> từ URL tìm kiếm Mercari, rồi bấm “Bắt đầu giám sát”.</li>
          <li>Mở đúng URL đó trên Mercari trong trình duyệt. Mỗi lần bạn tải lại trang, các tin hiển thị được gửi về 127.0.0.1.</li>
        </ol>
        <p className="text-[12px] text-zinc-500">Userscript không tự tải lại trang và không gửi request nào tới Mercari. Nếu Mercari hiển thị giá bằng VND (do vị trí của bạn), hãy đặt tỷ giá ở trên để lọc theo giá JPY (ước tính).</p>
      </section>

      <section className="card space-y-1 p-3 lg:col-span-2" data-testid="searchapi-settings">
        <h2 className="font-semibold">Nguồn tự động: SearchApi.io (tùy chọn, trả phí)</h2>
        <p className="text-[12px]">
          Trạng thái:{' '}
          <b className={settings?.searchapi?.configured ? 'text-emerald-700 dark:text-emerald-400' : 'text-amber-700 dark:text-amber-400'}>
            {settings?.searchapi?.configured ? 'đã có API key (key không bao giờ hiển thị ở đây)' : 'chưa cấu hình — nguồn searchapi bị khóa, không gửi request'}
          </b>
          {settings?.searchapi && <> · request từ lúc khởi động: <b className="num">{settings.searchapi.requests_this_process}</b> · giới hạn/giờ: <b className="num">{settings.searchapi.max_requests_per_hour ?? '—'}</b></>}
        </p>
        <p className="text-[12px] text-zinc-500">
          Bên thứ ba, KHÔNG liên kết hay được Mercari cho phép. Thêm <code>MH_SEARCHAPI_KEY=…</code> vào file <code>.env</code> rồi khởi động lại. Bạn chịu chi phí và điều khoản của SearchApi.
        </p>
        {settings?.searchapi && (
          <table className="text-[12px] num">
            <thead><tr><th className="th">Chu kỳ / 1 tìm kiếm</th><th className="th text-right">Request / tháng</th></tr></thead>
            <tbody>
              {Object.entries(settings.searchapi.requests_per_month_per_query).map(([s, n]) => (
                <tr key={s}><td className="td">{s}s</td><td className="td text-right">{n.toLocaleString('vi-VN')}</td></tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="text-[12px] text-zinc-500">{settings?.searchapi?.pricing_note}</p>
      </section>

      <section className="card space-y-1 p-3 lg:col-span-2">
        <h2 className="font-semibold">Telegram</h2>
        <p className="text-[12px] text-zinc-500" data-testid="telegram-deferred">{settings?.telegram.detail}</p>
      </section>
    </div>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { api, type TelegramStatus } from '../services/api';
import { fmtAgo, fmtTime } from '../services/format';

export function TelegramSettings() {
  const [st, setSt] = useState<TelegramStatus | null>(null);
  const [token, setToken] = useState('');
  const [chat, setChat] = useState('');
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [cands, setCands] = useState<{ chat_id: string; name: string; username?: string }[]>([]);

  const load = useCallback(async () => {
    const s = await api.telegram();
    setSt(s);
    setChat((c) => c || s.chat_id || '');
  }, []);
  useEffect(() => {
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [load]);

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
      load();
    }
  };
  const save = (body: Parameters<typeof api.saveTelegram>[0], okText = 'Đã lưu.') =>
    run('save', async () => {
      setSt(await api.saveTelegram(body));
      setMsg({ ok: true, text: okText });
    });

  if (!st) return <section className="card p-3 lg:col-span-2">Telegram…</section>;
  const conn = st.connection;

  return (
    <section className="card space-y-3 p-3 lg:col-span-2" data-testid="telegram-settings">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-semibold">Telegram</h2>
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" data-testid="tg-enabled" checked={st.enabled} onChange={(e) => save({ enabled: e.target.checked }, e.target.checked ? 'Đã bật Telegram.' : 'Đã tắt Telegram.')} />
          Bật thông báo Telegram
        </label>
        <span className={`rounded px-2 py-0.5 text-[12px] ${st.active ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400'}`} data-testid="tg-active">
          {st.active ? 'đang hoạt động' : st.enabled ? 'thiếu cấu hình' : 'đang tắt'}
        </span>
        <span className="text-[12px]">
          Kết nối:{' '}
          {conn.ok === true ? <b className="text-emerald-700 dark:text-emerald-400">OK{conn.bot ? ` (@${conn.bot})` : ''}</b> : conn.ok === false ? <b className="text-red-600">lỗi</b> : <span className="text-zinc-500">chưa kiểm tra</span>}
        </span>
      </div>
      {st.blocked_reason && (
        <div className="rounded border border-red-300 bg-red-50 px-2 py-1 text-[12px] text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200">
          Đã dừng gửi: {st.blocked_reason}. Sửa token / Chat ID rồi bấm Kiểm tra kết nối.
        </div>
      )}
      {msg && <div className={`text-[12px] ${msg.ok ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-600'}`} role="status">{msg.text}</div>}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="space-y-2">
          <div>
            <label className="label" htmlFor="tg-token">Bot token {st.token_masked && <span className="text-zinc-500">(đã lưu: {st.token_masked})</span>}</label>
            <div className="flex gap-2">
              <input id="tg-token" className="input" type="password" autoComplete="off" placeholder={st.token_set ? 'nhập token mới để thay' : '123456789:AA…'} value={token} onChange={(e) => setToken(e.target.value)} />
              <button className="btn" disabled={!token || busy !== null} onClick={() => save({ bot_token: token.trim() }, 'Đã lưu token.').then(() => setToken(''))}>Lưu</button>
            </div>
          </div>
          <div>
            <label className="label" htmlFor="tg-chat">Chat ID</label>
            <div className="flex flex-wrap gap-2">
              <input id="tg-chat" className="input num !w-48" value={chat} onChange={(e) => setChat(e.target.value)} placeholder="123456789" />
              <button className="btn" disabled={busy !== null || chat === (st.chat_id ?? '')} onClick={() => save({ chat_id: chat.trim() }, 'Đã lưu Chat ID.')}>Lưu</button>
              <button className="btn" data-testid="tg-detect" disabled={!st.token_set || busy !== null} onClick={() => run('detect', async () => {
                const r = await api.telegramDetectChat();
                setCands(r.saved ? [] : r.candidates);
                if (r.saved) { setChat(r.saved); setMsg({ ok: true, text: `Đã tìm thấy và lưu Chat ID ${r.saved}.` }); }
                else setMsg({ ok: false, text: r.error ?? (r.candidates.length ? 'Có nhiều chat — chọn một bên dưới.' : 'Không tìm thấy.') });
              })}>{busy === 'detect' ? 'Đang dò…' : 'Tự dò Chat ID'}</button>
            </div>
            {cands.length > 0 && (
              <div className="mt-1 flex flex-wrap gap-2 text-[12px]">
                {cands.map((c) => (
                  <button key={c.chat_id} className="btn" onClick={() => { setChat(c.chat_id); save({ chat_id: c.chat_id }, `Đã lưu Chat ID ${c.chat_id}.`); setCands([]); }}>
                    {c.name || c.username || c.chat_id} ({c.chat_id})
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn" data-testid="tg-verify" disabled={!st.token_set || busy !== null} onClick={() => run('verify', async () => {
              const r = await api.telegramVerify();
              setMsg(r.ok ? { ok: true, text: `Kết nối OK: @${r.bot}` } : { ok: false, text: r.error ?? 'Lỗi' });
            })}>{busy === 'verify' ? 'Đang kiểm tra…' : 'Kiểm tra kết nối'}</button>
            <button className="btn btn-primary" data-testid="tg-test" disabled={!st.token_set || !st.chat_id || busy !== null} onClick={() => run('test', async () => {
              const r = await api.telegramTest();
              setMsg(r.ok ? { ok: true, text: `Đã gửi tin thử (${r.delivery_ms != null ? Math.round(r.delivery_ms) : '?'} ms). Kiểm tra Telegram.` } : { ok: false, text: `Gửi thử thất bại (${r.status}): ${r.error ?? ''}` });
            })}>{busy === 'test' ? 'Đang gửi…' : 'Gửi tin thử'}</button>
            <button className="btn" data-testid="tg-test-deal" title="Gửi lại deal thật gần nhất app đã phát hiện, có ảnh, giá và nút Mercari — ghi rõ là TIN THỬ" disabled={!st.token_set || !st.chat_id || busy !== null} onClick={() => run('deal', async () => {
              const r = await api.telegramTestDeal();
              setMsg(r.ok ? { ok: true, text: `Đã gửi 1 deal thử (${r.method === 'photo' ? 'kèm ảnh' : 'dạng chữ'}, ${r.delivery_ms != null ? Math.round(r.delivery_ms) : '?'} ms).` } : { ok: false, text: `Gửi deal thử thất bại (${r.status}): ${r.error ?? ''}` });
            })}>{busy === 'deal' ? 'Đang gửi…' : 'Gửi thử 1 deal'}</button>
          </div>
        </div>

        <div className="space-y-2 text-[13px]">
          <label className="flex items-center gap-2"><input type="checkbox" checked={st.send_photos} onChange={(e) => save({ send_photos: e.target.checked })} /> Gửi kèm ảnh sản phẩm</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={st.price_drop} onChange={(e) => save({ price_drop: e.target.checked })} /> Báo giảm giá qua ngưỡng</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={st.health} onChange={(e) => save({ health: e.target.checked })} /> Báo khi nguồn ngừng có dữ liệu mới (sức khỏe giám sát)</label>
          <label className="flex items-center gap-2">
            Bỏ thông báo cũ hơn
            <select className="input !w-28" value={st.expire_s} onChange={(e) => save({ expire_s: Number(e.target.value) })}>
              {[60, 120, 300, 600, 1800, 3600].map((s) => <option key={s} value={s}>{s < 3600 ? `${s / 60} phút` : '1 giờ'}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 text-[12px] num" data-testid="tg-counts">
            <span>Gửi thành công gần nhất</span><b>{st.last_sent_at ? `${fmtTime(st.last_sent_at)} (${fmtAgo(st.last_sent_at)} trước)` : '—'}</b>
            <span>Đang chờ gửi</span><b>{st.pending}</b>
            <span>Đã gửi</span><b>{st.sent}</b>
            <span>Thất bại</span><b className={st.failed ? 'text-red-600' : ''}>{st.failed}</b>
            <span>Không rõ đã tới chưa (không gửi lại)</span><b>{st.unknown}</b>
            <span>Quá hạn, bỏ qua</span><b>{st.expired}</b>
          </div>
        </div>
      </div>

      <details className="text-[12px]" open={!st.token_set}>
        <summary className="cursor-pointer font-medium">Hướng dẫn cài đặt (2 phút)</summary>
        <ol className="ml-5 mt-1 list-decimal space-y-0.5">
          <li>Mở <b>@BotFather</b> trên Telegram.</li>
          <li>Gửi <code>/newbot</code>.</li>
          <li>Đặt tên cho bot và copy token BotFather trả về.</li>
          <li>Dán token vào ô “Bot token” ở trên rồi bấm Lưu.</li>
          <li>Mở bot vừa tạo và gửi <code>/start</code>.</li>
          <li>Bấm <b>Tự dò Chat ID</b>.</li>
          <li>Bấm <b>Kiểm tra kết nối</b>.</li>
          <li>Bấm <b>Gửi tin thử</b> và xem Telegram.</li>
          <li>Tick <b>Bật thông báo Telegram</b>.</li>
        </ol>
        <p className="mt-1 text-zinc-500">Token chỉ lưu trong máy bạn (data/), không hiện lại đầy đủ và không vào log. Ứng dụng phải đang chạy thì mới gửi được; không cần mở tab dashboard. Bật Telegram không gửi lại deal cũ.</p>
      </details>
    </section>
  );
}

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, type Currency, type ListingRow, type Settings, type Status } from './services/api';
import { beep, loadPrefs, savePrefs, showDesktop, type AlertPrefs } from './services/alerts';
import { fmtPrice, priceIn } from './services/format';
import { LangContext, useT, type Lang } from './services/i18n';
import { useEventStream, useStatus } from './hooks/useLive';
import { ModeBadge } from './components/ModeBadge';
import { MonitorPage } from './pages/MonitorPage';
import { WatchlistsPage } from './pages/WatchlistsPage';
import { BenchmarkPage } from './pages/BenchmarkPage';
import { SettingsPage } from './pages/SettingsPage';
import { HealthPage } from './pages/HealthPage';

export interface AppState {
  status: Status | null;
  refreshStatus: () => Promise<void>;
  settings: Settings | null;
  setSettings: (s: Settings) => void;
  prefs: AlertPrefs;
  setPrefs: (p: AlertPrefs) => void;
  liveTick: number; // increments on any data-changing SSE event
  freshEventIds: Set<number>; // events that arrived via SSE in this session
  sseConnected: boolean;
  lastAlertAt: string | null;
  currency: Currency; // display currency for prices (default VND)
  setCurrency: (c: Currency) => void;
}

const Ctx = createContext<AppState | null>(null);
export const useApp = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('no app context');
  return v;
};

type Page = 'monitor' | 'watchlists' | 'benchmark' | 'settings' | 'health';
const PAGES: Page[] = ['monitor', 'watchlists', 'benchmark', 'settings', 'health'];

function pageFromHash(): Page {
  const h = location.hash.replace('#/', '') as Page;
  return PAGES.includes(h) ? h : 'monitor';
}

export default function App() {
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem('mh.lang') as Lang) || 'vi');
  const [dark, setDark] = useState(() => localStorage.getItem('mh.theme') === 'dark');
  const [page, setPage] = useState<Page>(pageFromHash);
  const { status, refresh } = useStatus();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [prefs, setPrefsState] = useState<AlertPrefs>(loadPrefs);
  const [liveTick, setLiveTick] = useState(0);
  const [lastAlertAt, setLastAlertAt] = useState<string | null>(null);
  const [currency, setCurrencyState] = useState<Currency>(() => (localStorage.getItem('mh.currency') as Currency) || 'VND');
  const setCurrency = useCallback((c: Currency) => {
    setCurrencyState(c);
    localStorage.setItem('mh.currency', c);
  }, []);
  const currencyRef = useRef(currency);
  currencyRef.current = currency;
  const rateRef = useRef<number | null>(null);
  rateRef.current = settings?.vnd_per_jpy ?? null;
  const freshRef = useRef<Set<number>>(new Set());
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    localStorage.setItem('mh.theme', dark ? 'dark' : 'light');
  }, [dark]);
  useEffect(() => {
    localStorage.setItem('mh.lang', lang);
    document.documentElement.lang = lang;
  }, [lang]);
  useEffect(() => {
    const fn = () => setPage(pageFromHash());
    window.addEventListener('hashchange', fn);
    return () => window.removeEventListener('hashchange', fn);
  }, []);
  useEffect(() => {
    api.settings().then(setSettings).catch(() => undefined);
  }, []);

  useEffect(() => {
    const unread = status?.counts.unread ?? 0;
    document.title = unread ? `(${unread}) Mercari Hunter` : 'Mercari Hunter';
  }, [status?.counts.unread]);

  const setPrefs = useCallback((p: AlertPrefs) => {
    setPrefsState(p);
    savePrefs(p);
  }, []);

  const onEvent = useCallback(
    (event: string, data: unknown) => {
      if (event === 'alert') {
        const ev = data as ListingRow & { test?: boolean; title: string };
        if (!ev.test && ev.event_id) freshRef.current.add(ev.event_id);
        setLastAlertAt(new Date().toISOString());
        const p = prefsRef.current;
        if (p.sound) beep();
        if (p.desktop) {
          const cur = currencyRef.current;
          const pv = ev.test ? null : priceIn(ev, cur, rateRef.current);
          const pj = ev.test ? null : priceIn(ev, 'JPY', null);
          const shown = pv ? { ...pv, cur } : pj ? { ...pj, cur: 'JPY' as Currency } : null;
          const priceText = shown ? `${fmtPrice(shown.value, shown.cur)}${shown.estimated ? ' (ước tính)' : ''}` : '';
          const head = ev.test ? 'Mercari Hunter' : ev.kind === 'price_drop' ? `Giảm giá ${priceText}` : `Deal mới ${priceText}`;
          const body = ev.test ? ev.title : `${ev.title}\n${(ev.watch_names ?? []).join(', ')}${ev.is_fixture ? ' [FIXTURE]' : ''}`;
          showDesktop(head, body, ev.test ? null : ev.url, ev.thumbnail_url);
        }
      }
      if (['scan', 'alert', 'listings', 'reviewed', 'watches', 'status'].includes(event)) {
        if (event !== 'status') setLiveTick((t) => t + 1);
        void refresh();
      }
    },
    [refresh],
  );
  const sseConnected = useEventStream(onEvent);

  const state: AppState = useMemo(
    () => ({
      status,
      refreshStatus: refresh,
      settings,
      setSettings,
      prefs,
      setPrefs,
      liveTick,
      freshEventIds: freshRef.current,
      sseConnected,
      lastAlertAt,
      currency,
      setCurrency,
    }),
    [status, refresh, settings, prefs, setPrefs, liveTick, sseConnected, lastAlertAt, currency, setCurrency],
  );

  return (
    <LangContext.Provider value={lang}>
      <Ctx.Provider value={state}>
        <Shell page={page} lang={lang} setLang={setLang} dark={dark} setDark={setDark} />
      </Ctx.Provider>
    </LangContext.Provider>
  );
}

function Shell(props: { page: Page; lang: Lang; setLang: (l: Lang) => void; dark: boolean; setDark: (d: boolean) => void }) {
  const t = useT();
  const { status, refreshStatus, sseConnected, currency, setCurrency } = useApp();
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    setBusy(true);
    try {
      if (status?.monitoring) await api.stop();
      else await api.start();
      await refreshStatus();
    } finally {
      setBusy(false);
    }
  };
  const unread = status?.counts.unread ?? 0;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-zinc-200 bg-white/95 backdrop-blur dark:border-zinc-800 dark:bg-zinc-900/95">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
          <div className="flex items-center gap-2 font-semibold">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-600" />
            Mercari Hunter
          </div>
          <nav className="flex flex-wrap gap-0.5" aria-label="main">
            {PAGES.map((p) => (
              <a
                key={p}
                href={`#/${p}`}
                className={`rounded px-2 py-1 ${props.page === p ? 'bg-zinc-200 font-medium dark:bg-zinc-800' : 'text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800'}`}
              >
                {t(p)}
                {p === 'monitor' && unread > 0 && (
                  <span data-testid="unread-count" className="ml-1 rounded bg-amber-500 px-1 text-[11px] font-semibold text-white num">
                    {unread}
                  </span>
                )}
              </a>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {status && <ModeBadge status={status} />}
            <span
              title={sseConnected ? 'Live (SSE) connected' : 'Live connection lost — retrying'}
              className={`h-2 w-2 rounded-full ${sseConnected ? 'bg-emerald-500' : 'bg-red-500'}`}
              data-testid="sse-dot"
            />
            <button className={`btn ${status?.monitoring ? '' : 'btn-primary'}`} onClick={toggle} disabled={busy || !status} data-testid="toggle-monitoring">
              {status?.monitoring ? t('stop') : t('start')}
            </button>
            <select className="input !w-auto" value={currency} onChange={(e) => setCurrency(e.target.value as Currency)} aria-label="currency" data-testid="currency-select" title="Đơn vị hiển thị giá">
              <option value="VND">₫ VND</option>
              <option value="JPY">¥ JPY</option>
            </select>
            <select className="input !w-auto" value={props.lang} onChange={(e) => props.setLang(e.target.value as Lang)} aria-label="language">
              <option value="vi">VI</option>
              <option value="en">EN</option>
            </select>
            <button className="btn" onClick={() => props.setDark(!props.dark)} aria-label={t('theme')} title={t('theme')}>
              {props.dark ? '☀' : '☾'}
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1500px] px-3 py-3">
        {props.page === 'monitor' && <MonitorPage />}
        {props.page === 'watchlists' && <WatchlistsPage />}
        {props.page === 'benchmark' && <BenchmarkPage />}
        {props.page === 'settings' && <SettingsPage />}
        {props.page === 'health' && <HealthPage />}
      </main>
    </div>
  );
}

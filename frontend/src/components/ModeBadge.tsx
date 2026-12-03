import type { Status } from '../services/api';
import { useT } from '../services/i18n';

const modeStyle: Record<string, string> = {
  fixture: 'bg-violet-100 text-violet-800 border-violet-300 dark:bg-violet-950 dark:text-violet-300 dark:border-violet-800',
  companion: 'bg-sky-100 text-sky-800 border-sky-300 dark:bg-sky-950 dark:text-sky-300 dark:border-sky-800',
  live: 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800',
  blocked: 'bg-red-100 text-red-800 border-red-300 dark:bg-red-950 dark:text-red-300 dark:border-red-800',
};
const overallStyle: Record<string, string> = {
  running: 'text-emerald-700 dark:text-emerald-400',
  paused: 'text-zinc-500',
  degraded: 'text-amber-600 dark:text-amber-400',
  blocked: 'text-red-600 dark:text-red-400',
};

export function ModeBadge({ status }: { status: Status }) {
  const t = useT();
  return (
    <div className="flex items-center gap-1.5" data-testid="mode-badge">
      {status.data_modes.map((m) => (
        <span key={m} data-testid={`mode-${m}`} className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold uppercase ${modeStyle[m] ?? ''}`}>
          {m === 'fixture' ? 'FIXTURE' : m === 'companion' ? 'COMPANION' : m === 'live' ? 'LIVE' : m.toUpperCase()}
        </span>
      ))}
      <span data-testid="overall-state" data-state={status.overall} className={`text-[12px] font-semibold ${overallStyle[status.overall]}`}>
        ● {t(status.overall)}
      </span>
    </div>
  );
}

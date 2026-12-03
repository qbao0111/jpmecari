// Local alerts: desktop Notification API + WebAudio beep. Preferences live in localStorage.

export interface AlertPrefs {
  sound: boolean;
  desktop: boolean;
}

const KEY = 'mh.alertPrefs';

export function loadPrefs(): AlertPrefs {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return { sound: true, desktop: true, ...JSON.parse(raw) };
  } catch {
    /* ignore */
  }
  return { sound: true, desktop: true };
}

export function savePrefs(p: AlertPrefs) {
  localStorage.setItem(KEY, JSON.stringify(p));
}

export function notificationSupport(): 'unsupported' | NotificationPermission {
  if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported';
  return Notification.permission;
}

export async function requestNotificationPermission(): Promise<'unsupported' | NotificationPermission> {
  if (notificationSupport() === 'unsupported') return 'unsupported';
  return Notification.requestPermission();
}

let ctx: AudioContext | null = null;

/** Two short beeps. Browsers require a prior user gesture before audio can play. */
export function beep() {
  try {
    ctx = ctx ?? new AudioContext();
    if (ctx.state === 'suspended') void ctx.resume();
    const t0 = ctx.currentTime;
    for (const [i, f] of [880, 1320].entries()) {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.type = 'sine';
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + i * 0.18);
      g.gain.exponentialRampToValueAtTime(0.25, t0 + i * 0.18 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.18 + 0.15);
      o.connect(g).connect(ctx.destination);
      o.start(t0 + i * 0.18);
      o.stop(t0 + i * 0.18 + 0.16);
    }
  } catch {
    /* audio unavailable */
  }
}

export function showDesktop(title: string, body: string, url?: string | null, icon?: string | null) {
  if (notificationSupport() !== 'granted') return false;
  try {
    const n = new Notification(title, { body, icon: icon ?? undefined, tag: url ?? title });
    n.onclick = () => {
      window.focus();
      if (url) window.open(url, '_blank', 'noopener,noreferrer');
      n.close();
    };
    return true;
  } catch {
    return false;
  }
}

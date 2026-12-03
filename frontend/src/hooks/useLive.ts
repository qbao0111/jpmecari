import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type Status } from '../services/api';

type Handler = (event: string, data: unknown) => void;

/** One EventSource for the whole app; reconnects automatically (browser default). */
export function useEventStream(onEvent: Handler) {
  const ref = useRef(onEvent);
  ref.current = onEvent;
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    const es = new EventSource('/api/stream');
    const names = ['hello', 'status', 'scan', 'alert', 'listings', 'watches', 'reviewed'];
    const listeners = names.map((n) => {
      const fn = (e: MessageEvent) => {
        let data: unknown = null;
        try {
          data = JSON.parse(e.data);
        } catch {
          /* ignore */
        }
        ref.current(n, data);
      };
      es.addEventListener(n, fn as EventListener);
      return [n, fn] as const;
    });
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    return () => {
      listeners.forEach(([n, fn]) => es.removeEventListener(n, fn as EventListener));
      es.close();
    };
  }, []);
  return connected;
}

export function useStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try {
      setStatus(await api.status());
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  }, []);
  useEffect(() => {
    void refresh();
    const id = setInterval(refresh, 10000);
    return () => clearInterval(id);
  }, [refresh]);
  return { status, error, refresh };
}

/** Re-render every second (countdowns, "ago" labels). */
export function useNow(intervalMs = 1000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

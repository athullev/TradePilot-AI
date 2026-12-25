/**
 * Real-time notifications over WebSocket (/ws/notifications).
 *
 * - One shared connection per backend URL; reconnects with backoff
 *   (1 s doubling to 30 s) and resynchronises with ?since_id=<last id>.
 * - Notifications are de-duplicated by id.
 * - Browser notifications are shown for warning/critical/success events
 *   when the user has granted permission.
 * - Live mode only: mock mode never opens a socket.
 */
import { useEffect, useSyncExternalStore } from 'react';
import { getRuntimeApiConfig } from './config';
import { PLATFORM_ENDPOINTS } from './platform';

export interface PlatformNotification {
  id: number;
  kind: string;
  severity: 'info' | 'success' | 'warning' | 'critical';
  title: string;
  message: string;
  data: Record<string, unknown>;
  created_at: string;
  read: boolean;
}

export interface NotificationState {
  connection: 'idle' | 'connecting' | 'open' | 'reconnecting';
  notifications: PlatformNotification[];
  unread: number;
  lastError: string | null;
}

const MAX_KEPT = 300;

type SocketLike = Pick<WebSocket, 'close' | 'send'> & {
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: string }) => void) | null;
  onclose: ((ev: unknown) => void) | null;
  onerror: ((ev: unknown) => void) | null;
};

export function createNotificationStore(
  makeSocket: (url: string) => SocketLike = (url) => new WebSocket(url) as unknown as SocketLike,
  schedule: (fn: () => void, ms: number) => unknown = (fn, ms) => setTimeout(fn, ms),
  notifyBrowser: (n: PlatformNotification) => void = showBrowserNotification,
) {
  let state: NotificationState = { connection: 'idle', notifications: [], unread: 0, lastError: null };
  const listeners = new Set<() => void>();
  let socket: SocketLike | null = null;
  let baseUrl: string | null = null;
  let backoff = 1000;
  let stopped = true;
  let generation = 0;

  const emit = () => listeners.forEach((l) => l());
  const set = (patch: Partial<NotificationState>) => {
    state = { ...state, ...patch };
    emit();
  };

  function merge(incoming: PlatformNotification[], announce: boolean) {
    const byId = new Map(state.notifications.map((n) => [n.id, n]));
    const fresh: PlatformNotification[] = [];
    for (const n of incoming) {
      if (!byId.has(n.id)) fresh.push(n);
      byId.set(n.id, n);
    }
    const notifications = [...byId.values()].sort((a, b) => a.id - b.id).slice(-MAX_KEPT);
    set({ notifications, unread: notifications.filter((n) => !n.read).length });
    if (announce) fresh.forEach((n) => notifyBrowser(n));
  }

  function lastId(): number | null {
    const list = state.notifications;
    return list.length ? list[list.length - 1].id : null;
  }

  function open(gen = generation) {
    if (stopped || !baseUrl || gen !== generation) return;
    const url = baseUrl.replace(/^http/, 'ws').replace(/\/$/, '') + PLATFORM_ENDPOINTS.notificationsSocket(lastId());
    set({ connection: state.connection === 'idle' ? 'connecting' : 'reconnecting' });
    let ws: SocketLike;
    try {
      ws = makeSocket(url);
    } catch (error) {
      set({ lastError: String(error) });
      retry();
      return;
    }
    socket = ws;
    ws.onopen = () => {
      backoff = 1000;
      set({ connection: 'open', lastError: null });
    };
    ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data) as
          | { type: 'sync'; notifications: PlatformNotification[] }
          | { type: 'notification'; notification: PlatformNotification }
          | { type: 'pong' };
        if (message.type === 'sync') merge(message.notifications, false);
        if (message.type === 'notification') merge([message.notification], true);
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onerror = () => set({ lastError: 'Notification connection error.' });
    ws.onclose = () => {
      if (socket !== ws) return; // a superseded socket
      socket = null;
      if (!stopped) retry();
    };
  }

  function retry() {
    set({ connection: 'reconnecting' });
    const wait = backoff;
    const gen = generation;
    backoff = Math.min(backoff * 2, 30_000);
    schedule(() => open(gen), wait);
  }

  return {
    getState: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    start(url: string) {
      if (!stopped && url === baseUrl) return;
      this.stop();
      baseUrl = url;
      stopped = false;
      open();
    },
    stop() {
      stopped = true;
      generation += 1;
      backoff = 1000;
      const current = socket;
      socket = null;
      current?.close();
      set({ connection: 'idle' });
    },
    markAllReadLocally() {
      set({ notifications: state.notifications.map((n) => ({ ...n, read: true })), unread: 0 });
    },
  };
}

export function showBrowserNotification(n: PlatformNotification): void {
  if (n.severity === 'info') return;
  const NotificationApi = (globalThis as { Notification?: typeof Notification }).Notification;
  if (!NotificationApi || NotificationApi.permission !== 'granted') return;
  try {
    new NotificationApi(`TradePilot: ${n.title}`, { body: n.message, tag: `tradepilot-${n.id}` });
  } catch {
    /* some browsers require a service worker; the in-app centre still shows it */
  }
}

export async function requestBrowserNotifications(): Promise<string> {
  const NotificationApi = (globalThis as { Notification?: typeof Notification }).Notification;
  if (!NotificationApi) return 'unsupported';
  if (NotificationApi.permission === 'default') return NotificationApi.requestPermission();
  return NotificationApi.permission;
}

export const notificationStore = createNotificationStore();

export function useNotifications(): NotificationState {
  const { baseUrl, dataMode } = getRuntimeApiConfig();
  useEffect(() => {
    if (dataMode === 'live') notificationStore.start(baseUrl);
    else notificationStore.stop();
  }, [baseUrl, dataMode]);
  return useSyncExternalStore(notificationStore.subscribe, notificationStore.getState, notificationStore.getState);
}

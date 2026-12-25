import test from 'node:test';
import assert from 'node:assert/strict';

import { createNotificationStore, type PlatformNotification } from './notifications';
import { BROKER_TIMEFRAMES, PLATFORM_ENDPOINTS, fmtMoney, fmtPrice } from './platform';

class FakeSocket {
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: ((ev: unknown) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  closed = false;
  constructor(public url: string) {}
  send() {}
  close() {
    this.closed = true;
    this.onclose?.({});
  }
  deliver(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}

function note(id: number, severity: PlatformNotification['severity'] = 'warning', read = false): PlatformNotification {
  return { id, kind: 'risk_limit', severity, title: `n${id}`, message: 'm', data: {}, created_at: '2026-12-24T00:00:00Z', read };
}

function harness() {
  const sockets: FakeSocket[] = [];
  const timers: { fn: () => void; ms: number }[] = [];
  const announced: number[] = [];
  const store = createNotificationStore(
    (url) => {
      const s = new FakeSocket(url);
      sockets.push(s);
      return s;
    },
    (fn, ms) => timers.push({ fn, ms }),
    (n) => announced.push(n.id),
  );
  return { store, sockets, timers, announced };
}

test('notification store syncs history without announcing it, then announces pushes', () => {
  const { store, sockets, announced } = harness();
  store.start('http://127.0.0.1:8000');
  assert.equal(sockets.length, 1);
  assert.equal(sockets[0].url, 'ws://127.0.0.1:8000/ws/notifications');
  sockets[0].onopen?.({});
  assert.equal(store.getState().connection, 'open');
  sockets[0].deliver({ type: 'sync', notifications: [note(1, 'info', true), note(2)] });
  assert.equal(store.getState().notifications.length, 2);
  assert.equal(store.getState().unread, 1);
  assert.deepEqual(announced, []);
  sockets[0].deliver({ type: 'notification', notification: note(3, 'critical') });
  assert.deepEqual(announced, [3]);
  assert.equal(store.getState().unread, 2);
});

test('notification store de-duplicates by id', () => {
  const { store, sockets, announced } = harness();
  store.start('http://x');
  sockets[0].deliver({ type: 'notification', notification: note(5) });
  sockets[0].deliver({ type: 'notification', notification: note(5) });
  sockets[0].deliver({ type: 'sync', notifications: [note(5)] });
  assert.equal(store.getState().notifications.length, 1);
  assert.deepEqual(announced, [5]);
});

test('notification store reconnects with backoff and resyncs from the last id', () => {
  const { store, sockets, timers } = harness();
  store.start('http://x');
  sockets[0].deliver({ type: 'sync', notifications: [note(7), note(9)] });
  sockets[0].onclose?.({});
  assert.equal(store.getState().connection, 'reconnecting');
  assert.equal(timers.at(-1)?.ms, 1000);
  timers.at(-1)!.fn();
  assert.equal(sockets.length, 2);
  assert.ok(sockets[1].url.endsWith('/ws/notifications?since_id=9'));
  sockets[1].onclose?.({});
  assert.equal(timers.at(-1)?.ms, 2000);
});

test('stale reconnect timers never open a second socket after restart', () => {
  const { store, sockets, timers } = harness();
  store.start('http://x');
  sockets[0].onclose?.({}); // schedules a retry
  const stale = timers.at(-1)!;
  store.stop();
  store.start('http://x');
  assert.equal(sockets.length, 2);
  stale.fn();
  assert.equal(sockets.length, 2);
});

test('stop closes the socket and does not reconnect; markAllReadLocally clears unread', () => {
  const { store, sockets, timers } = harness();
  store.start('http://x');
  sockets[0].deliver({ type: 'sync', notifications: [note(1), note(2)] });
  store.markAllReadLocally();
  assert.equal(store.getState().unread, 0);
  const before = timers.length;
  store.stop();
  assert.ok(sockets[0].closed);
  assert.equal(timers.length, before);
  assert.equal(store.getState().connection, 'idle');
});

test('malformed frames are ignored', () => {
  const { store, sockets } = harness();
  store.start('http://x');
  sockets[0].onmessage?.({ data: 'not json' });
  assert.equal(store.getState().notifications.length, 0);
});

test('platform endpoints and formatters', () => {
  assert.equal(PLATFORM_ENDPOINTS.notificationsSocket(null), '/ws/notifications');
  assert.equal(PLATFORM_ENDPOINTS.notificationsSocket(4), '/ws/notifications?since_id=4');
  assert.deepEqual([...BROKER_TIMEFRAMES], ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1']);
  assert.equal(fmtPrice(27537.5, 2), '27537.50');
  assert.equal(fmtPrice(null, 2), '—');
  assert.equal(fmtMoney(null), '—');
  assert.ok(fmtMoney(-12.5).includes('12.50'));
});

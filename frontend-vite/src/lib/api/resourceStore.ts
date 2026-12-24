/**
 * Shared, polled backend resources.
 *
 * - One request per key at a time, however many components read it.
 * - Polls at the shortest interval any subscriber asked for (0 = once).
 * - Pauses while the browser tab is hidden; refreshes on return.
 * - Keeps the last good data when a refresh fails, and reports the error.
 *
 * Framework-free so it can be unit-tested; useResource wraps it for React.
 */

export interface ResourceState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  updatedAt: number | null;
}

type Fetcher<T> = (signal: AbortSignal) => Promise<T>;

interface Entry<T> {
  state: ResourceState<T>;
  fetcher: Fetcher<T>;
  listeners: Set<() => void>;
  intervals: Map<symbol, number>;
  timer: ReturnType<typeof setTimeout> | null;
  inflight: Promise<void> | null;
  controller: AbortController | null;
}

export interface Scheduler {
  setTimeout: (fn: () => void, ms: number) => ReturnType<typeof setTimeout>;
  clearTimeout: (id: ReturnType<typeof setTimeout>) => void;
  isHidden: () => boolean;
  now: () => number;
}

const browserScheduler: Scheduler = {
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (id) => clearTimeout(id),
  isHidden: () => typeof document !== 'undefined' && document.visibilityState === 'hidden',
  now: () => Date.now(),
};

export const EMPTY_STATE: ResourceState<never> = Object.freeze({
  data: null,
  error: null,
  loading: true,
  updatedAt: null,
});

export function createResourceStore(scheduler: Scheduler = browserScheduler) {
  const entries = new Map<string, Entry<unknown>>();

  function notify(entry: Entry<unknown>) {
    entry.listeners.forEach((listener) => listener());
  }

  function interval(entry: Entry<unknown>): number {
    const values = [...entry.intervals.values()].filter((v) => v > 0);
    return values.length ? Math.min(...values) : 0;
  }

  function schedule(key: string) {
    const entry = entries.get(key);
    if (!entry) return;
    if (entry.timer) scheduler.clearTimeout(entry.timer);
    entry.timer = null;
    const ms = interval(entry);
    if (ms > 0 && entry.listeners.size > 0) {
      entry.timer = scheduler.setTimeout(() => {
        void refresh(key);
      }, ms);
    }
  }

  function refresh(key: string): Promise<void> {
    const entry = entries.get(key);
    if (!entry) return Promise.resolve();
    if (entry.inflight) return entry.inflight;

    if (scheduler.isHidden()) {
      schedule(key);
      return Promise.resolve();
    }

    const controller = new AbortController();
    entry.controller = controller;
    entry.state = { ...entry.state, loading: true };
    notify(entry);

    entry.inflight = entry
      .fetcher(controller.signal)
      .then(
        (data) => {
          entry.state = { data, error: null, loading: false, updatedAt: scheduler.now() };
        },
        (err: unknown) => {
          if (controller.signal.aborted) return;
          entry.state = {
            ...entry.state,
            error: err instanceof Error ? err.message : String(err),
            loading: false,
          };
        },
      )
      .finally(() => {
        entry.inflight = null;
        entry.controller = null;
        notify(entry);
        schedule(key);
      });

    return entry.inflight;
  }

  function subscribe<T>(
    key: string,
    fetcher: Fetcher<T>,
    intervalMs: number,
    listener: () => void,
  ): () => void {
    let entry = entries.get(key) as Entry<T> | undefined;
    const token = Symbol(key);

    if (!entry) {
      entry = {
        state: { ...EMPTY_STATE },
        fetcher,
        listeners: new Set(),
        intervals: new Map(),
        timer: null,
        inflight: null,
        controller: null,
      };
      entries.set(key, entry as Entry<unknown>);
    } else {
      entry.fetcher = fetcher;
    }

    entry.listeners.add(listener);
    entry.intervals.set(token, intervalMs);

    const isFirst = entry.listeners.size === 1;
    const stale = entry.state.updatedAt === null;
    if (isFirst || stale) {
      void refresh(key);
    } else {
      schedule(key);
    }

    return () => {
      const current = entries.get(key);
      if (!current) return;
      current.listeners.delete(listener);
      current.intervals.delete(token);
      if (current.listeners.size === 0) {
        if (current.timer) scheduler.clearTimeout(current.timer);
        current.timer = null;
        current.controller?.abort();
      } else {
        schedule(key);
      }
    };
  }

  function getState<T>(key: string): ResourceState<T> {
    return (entries.get(key)?.state as ResourceState<T>) ?? EMPTY_STATE;
  }

  function refreshAll() {
    entries.forEach((entry, key) => {
      if (entry.listeners.size > 0) void refresh(key);
    });
  }

  function clear() {
    entries.forEach((entry) => {
      if (entry.timer) scheduler.clearTimeout(entry.timer);
      entry.controller?.abort();
    });
    entries.clear();
  }

  return { subscribe, getState, refresh, refreshAll, clear };
}

export const resourceStore = createResourceStore();

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') resourceStore.refreshAll();
  });
}

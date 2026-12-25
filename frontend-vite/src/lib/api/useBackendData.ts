import { useCallback, useRef, useSyncExternalStore } from 'react';
import { getRuntimeApiConfig, REFRESH_MS } from './config';
import { EMPTY_STATE, resourceStore, type ResourceState } from './resourceStore';
import { defaultSessionDate } from './sessionDates';
import { toLiveQuote } from './mappers';
import { DISPLAY_SYMBOLS } from './symbols';
import { liveService, type TpoSegment } from './tradingService';
import type { ChartTimeframe, IndexSymbol } from '../../types/trading';

export interface ResourceResult<T> extends ResourceState<T> {
  refresh: () => void;
}

/**
 * Subscribe a component to a shared backend resource. In mock mode
 * (enabled = false) no request is made and the state stays empty.
 */
export function useResource<T>(
  name: string,
  fetcher: (signal: AbortSignal) => Promise<T>,
  intervalMs: number,
  enabled = true,
): ResourceResult<T> {
  const { baseUrl } = getRuntimeApiConfig();
  const key = `${baseUrl}|${name}`;
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const subscribe = useCallback(
    (listener: () => void) => {
      if (!enabled) return () => undefined;
      return resourceStore.subscribe<T>(
        key,
        (signal) => fetcherRef.current(signal),
        intervalMs,
        listener,
      );
    },
    [key, intervalMs, enabled],
  );

  const getSnapshot = useCallback(
    () => (enabled ? resourceStore.getState<T>(key) : (EMPTY_STATE as ResourceState<T>)),
    [key, enabled],
  );

  const state = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  return {
    ...state,
    loading: enabled ? state.loading : false,
    refresh: () => {
      if (enabled) void resourceStore.refresh(key);
    },
  };
}

function liveEnabled(): boolean {
  return getRuntimeApiConfig().dataMode === 'live';
}

export function useHealth() {
  return useResource('health', (signal) => liveService.getHealth({ signal }), REFRESH_MS.status, liveEnabled());
}

export function useMt5Status() {
  return useResource('mt5-status', (signal) => liveService.getMt5Status({ signal }), REFRESH_MS.status, liveEnabled());
}

export function useStrategyAlerts(limit = 100) {
  return useResource(
    `alerts:${limit}`,
    (signal) => liveService.getAlerts(limit, { signal }),
    REFRESH_MS.alerts,
    liveEnabled(),
  );
}

export function useStrategyCatalog() {
  return useResource(
    'strategy-catalog',
    (signal) => liveService.getStrategyCatalog({ signal }),
    REFRESH_MS.catalog,
    liveEnabled(),
  );
}

export function useQuoteBars(symbol: IndexSymbol, timeframe: ChartTimeframe) {
  return useResource(
    `bars:${symbol}:${timeframe}`,
    (signal) => liveService.getQuoteBars(symbol, timeframe, 200, { signal }),
    REFRESH_MS.bars,
    liveEnabled(),
  );
}

export function useTpoProfile(symbol: IndexSymbol, segment: TpoSegment, sessionDate?: string) {
  const date = sessionDate ?? defaultSessionDate(segment, Date.now());
  return useResource(
    `tpo:${symbol}:${segment}:${date}`,
    (signal) => liveService.getTpoProfile(symbol, segment, date, { signal }),
    REFRESH_MS.tpo,
    liveEnabled(),
  );
}

/** Live quotes for both dashboard symbols, from /mt5/status + /health. */
export function useLiveQuotes() {
  const status = useMt5Status();
  const health = useHealth();
  const now = Date.now();
  const quotes = DISPLAY_SYMBOLS.map((symbol) => toLiveQuote(symbol, status.data, health.data, now));

  return {
    quotes,
    status,
    health,
    loading: status.loading && status.data === null,
    error: status.error,
    refresh: () => {
      status.refresh();
      health.refresh();
    },
  };
}

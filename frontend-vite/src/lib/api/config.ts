/**
 * Backend connection configuration.
 *
 * VITE_API_BASE_URL  FastAPI base URL (default http://127.0.0.1:8000)
 * VITE_DATA_MODE     "live" (default): real FastAPI data
 *                    "mock": labelled simulated fixtures only
 *
 * The legacy value "fastapi" is treated as "live". The Settings page can
 * override both at runtime (stored in this browser only).
 */
export type DataMode = 'live' | 'mock';

export interface ApiConfig {
  baseUrl: string;
  dataMode: DataMode;
  timeoutMs: number;
}

export function normaliseDataMode(value: unknown): DataMode {
  return value === 'mock' ? 'mock' : 'live';
}

export const DEFAULT_API_CONFIG: ApiConfig = {
  baseUrl: import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
  dataMode: normaliseDataMode(import.meta.env?.VITE_DATA_MODE),
  timeoutMs: 8000,
};

let runtimeConfig: ApiConfig = { ...DEFAULT_API_CONFIG };

/** Called by App whenever the user's settings change. */
export function setRuntimeApiConfig(update: Partial<ApiConfig>): void {
  runtimeConfig = {
    ...runtimeConfig,
    ...update,
    dataMode: normaliseDataMode(update.dataMode ?? runtimeConfig.dataMode),
  };
}

export function getRuntimeApiConfig(): ApiConfig {
  return runtimeConfig;
}

/** Real FastAPI endpoints only. Every path here exists in backend/main.py. */
export const ENDPOINTS = {
  health: '/health',
  mt5Status: '/mt5/status',
  alerts: (limit = 100) => `/alerts?limit=${limit}`,
  strategyCatalog: '/strategy/catalog',
  quoteBars: (brokerSymbol: string, timeframe: string, limit = 200) =>
    `/market-data/quote-bars/${encodeURIComponent(brokerSymbol)}?timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`,
  tpo: (brokerSymbol: string, segment: string, sessionDate?: string) =>
    `/market-profile/tpo/${encodeURIComponent(brokerSymbol)}?segment=${encodeURIComponent(segment)}` +
    (sessionDate ? `&session_date=${encodeURIComponent(sessionDate)}` : ''),
  orderFlowSummary: (canonicalSymbol: string) =>
    `/order-flow/summary/${encodeURIComponent(canonicalSymbol)}?market_type=cfd`,
} as const;

/** Refresh intervals. Requests pause while the browser tab is hidden. */
export const REFRESH_MS = {
  status: 5_000,
  alerts: 30_000,
  bars: 30_000,
  tpo: 60_000,
  catalog: 0, // static: fetched once
} as const;

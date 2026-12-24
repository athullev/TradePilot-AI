/**
 * FastAPI backend integration configuration.
 * All data in this frontend prototype currently resolves from clearly labelled mock fixtures.
 * Switch `VITE_DATA_MODE=fastapi` and set `VITE_API_BASE_URL` once the FastAPI server is deployed.
 */
export interface ApiConfig {
  baseUrl: string;
  dataMode: 'mock' | 'fastapi';
  timeoutMs: number;
}

export const DEFAULT_API_CONFIG: ApiConfig = {
  baseUrl: import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000',
  dataMode: (import.meta.env.VITE_DATA_MODE === 'fastapi' ? 'fastapi' : 'mock'),
  timeoutMs: 8000,
};

export const FASTAPI_ENDPOINTS = {
  overview: (timeframe: string) => `/api/v1/overview?timeframe=${encodeURIComponent(timeframe)}`,
  quotes: '/api/v1/market/quotes',
  candles: (symbol: string, tf: string) =>
    `/api/v1/market/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(tf)}`,
  strategies: '/api/v1/strategies',
  orderFlow: (symbol: string) => `/api/v1/orderflow?symbol=${encodeURIComponent(symbol)}`,
  alerts: '/api/v1/alerts',
  riskProfile: '/api/v1/risk/profile',
  paperPositions: '/api/v1/paper/positions',
  health: '/health',
} as const;

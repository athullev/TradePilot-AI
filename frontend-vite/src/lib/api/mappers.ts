/**
 * Pure functions turning backend responses into view models.
 * No network, no React: unit-tested in mappers.test.ts.
 */
import type { IndexSymbol } from '../../types/trading';
import type {
  BackendAlert,
  CfdSpec,
  HealthResponse,
  Mt5StatusResponse,
  QuoteBar,
} from './backendTypes';
import { SYMBOL_MAP, displaySymbolFor } from './symbols';

/** How a number on screen was obtained. */
export type DataKind = 'live' | 'quote-derived' | 'simulated' | 'unavailable';

export type Freshness = 'fresh' | 'stale' | 'no_data';

export const DEFAULT_MAX_TICK_AGE_SECONDS = 60;

export interface LiveQuoteView {
  symbol: IndexSymbol;
  brokerSymbol: string;
  bid: number | null;
  ask: number | null;
  mid: number | null;
  spread: number | null;
  lastTickTime: string | null;
  ageSeconds: number | null;
  freshness: Freshness;
  pollerStatus: string | null;
  error: string | null;
  digits: number | null;
  spec: CfdSpec | null;
}

function validPrice(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0;
}

export function tickAgeSeconds(tickTime: string | null, nowMs: number): number | null {
  if (!tickTime) return null;
  const parsed = Date.parse(tickTime);
  if (Number.isNaN(parsed)) return null;
  return Math.max(0, (nowMs - parsed) / 1000);
}

export function classifyFreshness(
  ageSeconds: number | null,
  maxAgeSeconds: number = DEFAULT_MAX_TICK_AGE_SECONDS,
): Freshness {
  if (ageSeconds === null) return 'no_data';
  return ageSeconds <= maxAgeSeconds ? 'fresh' : 'stale';
}

/** Decimal places from the broker spec; null if the spec is unknown. */
export function priceDecimals(spec: CfdSpec | null | undefined): number | null {
  if (!spec || spec.status !== 'known' || spec.digits === null) return null;
  return spec.digits;
}

export function toLiveQuote(
  symbol: IndexSymbol,
  status: Mt5StatusResponse | null,
  health: HealthResponse | null,
  nowMs: number,
): LiveQuoteView {
  const brokerSymbol = SYMBOL_MAP[symbol].brokerSymbol;
  const details = status?.symbols?.[brokerSymbol];
  const spec = status?.symbol_specs?.[brokerSymbol] ?? null;
  const maxAge = health?.market_data?.max_tick_age_seconds ?? DEFAULT_MAX_TICK_AGE_SECONDS;

  const bid = validPrice(details?.last_bid) ? details!.last_bid! : null;
  const ask = validPrice(details?.last_ask) ? details!.last_ask! : null;
  const coherent = bid !== null && ask !== null && bid <= ask;
  const lastTickTime = details?.last_tick_time ?? null;
  const ageSeconds = tickAgeSeconds(lastTickTime, nowMs);

  return {
    symbol,
    brokerSymbol,
    bid: coherent ? bid : null,
    ask: coherent ? ask : null,
    mid: coherent ? (bid! + ask!) / 2 : null,
    spread: coherent ? ask! - bid! : null,
    lastTickTime,
    ageSeconds,
    freshness: coherent ? classifyFreshness(ageSeconds, maxAge) : 'no_data',
    pollerStatus: details?.status ?? null,
    error: details?.error ?? null,
    digits: priceDecimals(spec),
    spec,
  };
}

export type ConnectionState =
  | 'mock'
  | 'loading'
  | 'backend_unreachable'
  | 'mt5_disconnected'
  | 'stale'
  | 'live';

export interface ConnectionSummary {
  state: ConnectionState;
  label: string;
  detail: string;
}

export function summariseConnection(
  health: HealthResponse | null,
  error: string | null,
  mockMode: boolean,
): ConnectionSummary {
  if (mockMode) {
    return {
      state: 'mock',
      label: 'Mock mode',
      detail: 'Simulated prototype data. Not live market prices.',
    };
  }
  if (error) {
    return { state: 'backend_unreachable', label: 'Backend offline', detail: error };
  }
  if (!health) {
    return { state: 'loading', label: 'Connecting…', detail: 'Contacting the FastAPI backend.' };
  }
  if (!health.mt5?.connected) {
    return {
      state: 'mt5_disconnected',
      label: 'MT5 disconnected',
      detail: health.mt5?.last_error ?? 'The MT5 terminal is not connected.',
    };
  }
  if (health.market_data?.status !== 'fresh') {
    return {
      state: 'stale',
      label: health.market_data?.status === 'no_data' ? 'No quotes yet' : 'Quotes stale',
      detail: health.issues?.[0] ?? 'Quotes are older than the freshness limit.',
    };
  }
  return { state: 'live', label: 'Live MT5', detail: 'Receiving fresh MT5 quotes.' };
}

export interface StrategyAlertView {
  id: string;
  symbol: IndexSymbol | null;
  backendSymbol: string;
  strategy: string;
  direction: 'bullish' | 'bearish' | null;
  score: number | null;
  setupQuality: string | null;
  status: string;
  message: string;
  createdAt: string;
  acknowledged: boolean;
  isTestAlert: boolean;
}

export function humaniseStrategy(id: string): string {
  return id
    .split('_')
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}

export function toStrategyAlert(alert: BackendAlert): StrategyAlertView {
  const direction = alert.direction === 'bullish' || alert.direction === 'bearish'
    ? alert.direction
    : null;
  const source = typeof alert.payload?.source === 'string' ? alert.payload.source : '';

  return {
    id: String(alert.id),
    symbol: displaySymbolFor(alert.symbol),
    backendSymbol: alert.symbol,
    strategy: humaniseStrategy(alert.strategy),
    direction,
    score: typeof alert.score === 'number' ? alert.score : null,
    setupQuality: alert.setup_quality,
    status: alert.status,
    message: alert.message ?? '',
    createdAt: alert.created_at,
    acknowledged: alert.status === 'acknowledged' || alert.acknowledged_at !== null,
    isTestAlert: alert.strategy.startsWith('test') || source.includes('test'),
  };
}

export interface ChartCandle {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
}

export function toChartCandles(bars: QuoteBar[]): ChartCandle[] {
  const candles: ChartCandle[] = [];
  for (const bar of bars) {
    const time = Math.floor(Date.parse(bar.time) / 1000);
    if (!Number.isFinite(time)) continue;
    if (![bar.open, bar.high, bar.low, bar.close].every(validPrice)) continue;
    candles.push({ time, open: bar.open, high: bar.high, low: bar.low, close: bar.close });
  }
  candles.sort((a, b) => a.time - b.time);
  return candles.filter((c, i) => i === 0 || c.time !== candles[i - 1].time);
}

/**
 * Exponential moving average of candle closes. A quote-derived
 * indicator (midpoint closes), returned only once `period` closes exist.
 */
export function emaOfCloses(candles: ChartCandle[], period = 20): { time: number; value: number }[] {
  if (!Number.isInteger(period) || period < 1 || candles.length < period) return [];
  const k = 2 / (period + 1);
  let ema = candles.slice(0, period).reduce((sum, c) => sum + c.close, 0) / period;
  const out = [{ time: candles[period - 1].time, value: ema }];
  for (let i = period; i < candles.length; i += 1) {
    ema = candles[i].close * k + ema * (1 - k);
    out.push({ time: candles[i].time, value: ema });
  }
  return out;
}

export function formatAge(ageSeconds: number | null): string {
  if (ageSeconds === null) return '—';
  if (ageSeconds < 60) return `${Math.round(ageSeconds)}s ago`;
  if (ageSeconds < 3600) return `${Math.round(ageSeconds / 60)}m ago`;
  if (ageSeconds < 86400) return `${Math.round(ageSeconds / 3600)}h ago`;
  return `${Math.round(ageSeconds / 86400)}d ago`;
}

/** Format a price; null shows an em dash. Never invents a value. */
export function formatQuotePrice(value: number | null, decimals: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  const places = decimals ?? 2;
  return value.toLocaleString('en-US', {
    minimumFractionDigits: places,
    maximumFractionDigits: places,
  });
}

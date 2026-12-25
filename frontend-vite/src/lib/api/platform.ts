/**
 * Trading-platform API: types, endpoints and polling hooks for the
 * account, instruments, watchlist, broker candles, AMT analysis, signals,
 * execution, positions and analytics. Every path exists in
 * backend/api_platform.py.
 */
import { apiFetch } from './client';
import { useResource } from './useBackendData';
import { getRuntimeApiConfig } from './config';

// ---------------- types ----------------

export interface AccountSnapshot {
  status: 'connected' | 'disconnected' | 'no_account';
  connected: boolean;
  message?: string;
  checked_at: string;
  login_masked?: string;
  server?: string;
  company?: string;
  currency?: string;
  leverage?: number;
  account_type?: 'demo' | 'contest' | 'real' | 'unknown';
  margin_mode?: string;
  balance?: number;
  equity?: number;
  floating_profit?: number;
  margin?: number;
  margin_free?: number;
  margin_level?: number | null;
  trading_permissions?: {
    account_trade_allowed: boolean;
    account_expert_trading_allowed: boolean;
    terminal_algo_trading_enabled: boolean;
    terminal_trade_api_disabled: boolean;
  };
  verification: { verified_demo: boolean; identity: string; reasons: string[]; evidence: string[]; locked_server?: string };
}

export interface DailyPnl { closed: number; floating: number; total: number; since: string }

export interface AccountSummary {
  account: AccountSnapshot;
  daily_pnl: DailyPnl | null;
  open_positions: number | null;
  execution_mode: ExecutionMode;
}

export interface InstrumentSummary {
  symbol: string;
  description: string;
  category: string;
  trade_mode: string;
  tradable: boolean;
  calc_mode: string;
  digits: number;
  in_watchlist?: boolean;
  favourite?: boolean;
}

export interface InstrumentSearch {
  total_discovered: number;
  total_matches: number;
  categories: Record<string, { count: number; tradable: number }>;
  instruments: InstrumentSummary[];
}

export interface WatchQuote {
  symbol: string;
  status: 'fresh' | 'stale' | 'invalid_quote' | 'waiting_for_tick' | 'waiting_for_poll' | 'disconnected' | 'error' | 'unknown_symbol';
  bid?: number | null;
  ask?: number | null;
  spread?: number | null;
  spread_points?: number | null;
  digits?: number;
  tick_time?: string;
  age_seconds?: number;
  change?: number | null;
  change_percent?: number | null;
  previous_daily_close?: number | null;
  tradable?: boolean;
  trade_mode?: string;
  error?: string | null;
}

export interface WatchlistResponse {
  watchlist: { symbol: string; favourite: boolean; position: number }[];
  quotes: WatchQuote[];
}

export interface BrokerBar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  real_volume: number | null;
}

export interface CandlesResponse {
  status: string;
  message?: string | null;
  symbol: string;
  timeframe: string;
  source: string;
  bars: BrokerBar[];
  gaps: { count: number };
  real_volume_available: boolean;
  notes: string[];
}

export interface BarProfile {
  poc: number;
  vah: number;
  val: number;
  row_size: number;
  periods: number;
  high: number;
  low: number;
}

export interface Provenance {
  metric: string;
  available: boolean;
  source: string;
  method: string;
  timestamp: string;
  validation: string;
  reason: string | null;
}

export interface StrategyResult {
  strategy: string;
  eligible: boolean;
  direction: string | null;
  status: string;
  reasons: string[];
  order_flow_inputs?: string;
  note?: string;
}

export interface AmtAnalysis {
  symbol: string;
  status: 'ok' | 'no_data' | 'unavailable';
  reason?: string;
  checked_at: string;
  session?: { rule: string; date: string };
  last_close?: number | null;
  current_profile?: BarProfile | null;
  previous_profile?: BarProfile | null;
  value_migration?: { state: string; message: string };
  acceptance?: { status: string; direction: string | null; message: string } | null;
  regime?: { regime: string; direction?: string; message?: string } | null;
  order_flow?: { genuine_trade_data: boolean; reason?: string | null; trade_ticks_last_hour?: number };
  strategies?: Record<string, StrategyResult> | null;
  provenance?: Provenance[];
  profile_label?: string;
}

export interface Signal {
  id: number;
  strategy: string;
  symbol: string;
  direction: string | null;
  regime: string | null;
  model: string;
  status: string;
  entry: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  volume: number | null;
  risk_percent: number | null;
  reward_risk: number | null;
  data_source: string;
  invalidation: string | null;
  reasons: string[];
  history: { status: string; at: string; note: string }[];
  created_at: string;
}

export interface ExecutionMode { requested: string; effective: 'SIGNAL_ONLY' | 'DEMO_AUTO'; message: string | null }

export interface ExecutionStatus {
  mode: ExecutionMode;
  kill_switch: { active: boolean; reason: string | null; changed_at: string | null };
  risk_settings: Record<string, number | number[] | null>;
  account_verified_demo: boolean;
  algo_trading_enabled: boolean;
  live_auto: { available: boolean; message: string };
  last_reconcile: { at: string; open_positions: number; tradepilot_positions: number; unprotected: number[] } | null;
}

export interface LivePosition {
  ticket: number;
  symbol: string;
  side: 'buy' | 'sell';
  volume: number;
  entry_price: number;
  current_price: number;
  stop_loss: number | null;
  take_profit: number | null;
  floating_profit: number;
  opened_at: string | null;
  source: 'tradepilot' | 'manual_or_other';
}

export interface OrderRecord {
  id: number;
  client_ref: string;
  signal_id: number | null;
  symbol: string;
  side: string;
  volume: number;
  requested_price: number | null;
  stop_loss: number;
  take_profit: number | null;
  status: string;
  message: string | null;
  order_ticket: number | null;
  position_ticket: number | null;
  fill_price: number | null;
  close_reason: string | null;
  profit: number | null;
  created_at: string;
  closed_at: string | null;
}

export interface ClosedTrade {
  position_id: number;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  exit_price: number;
  opened_at: string;
  closed_at: string;
  profit: number;
  close_reason: string;
  source: string;
  strategy: string | null;
  r_multiple: number | null;
}

export interface AnalyticsSummary {
  status: string;
  message?: string;
  source?: string;
  trade_count?: number;
  trades?: ClosedTrade[];
  metrics?: {
    net_profit: number;
    win_rate_percent: number;
    profit_factor: number | null;
    average_win: number | null;
    average_loss: number | null;
    average_r_multiple: number | null;
    r_multiple_trades: number;
    max_drawdown_closed_trades: number;
  } | null;
  daily?: { period: string; profit: number; trades: number; wins: number }[];
  monthly?: { period: string; profit: number; trades: number; wins: number }[];
  by_strategy?: { strategy: string; trades: number; net_profit: number; win_rate_percent: number }[];
}

// ---------------- endpoints ----------------

const enc = encodeURIComponent;

export const PLATFORM_ENDPOINTS = {
  accountSummary: '/account/summary',
  instruments: (query: string, category: string | null, tradableOnly: boolean, limit = 100, offset = 0) =>
    `/instruments?query=${enc(query)}&tradable_only=${tradableOnly}&limit=${limit}&offset=${offset}` +
    (category ? `&category=${enc(category)}` : ''),
  watchlist: '/watchlist',
  watchlistItem: (symbol: string) => `/watchlist/${enc(symbol)}`,
  watchlistFavourite: (symbol: string) => `/watchlist/${enc(symbol)}/favourite`,
  candles: (symbol: string, timeframe: string, limit = 300) =>
    `/candles/${enc(symbol)}?timeframe=${enc(timeframe)}&limit=${limit}`,
  amt: (symbol: string) => `/amt/${enc(symbol)}`,
  signals: (limit = 100) => `/signals?limit=${limit}`,
  strategySettings: '/strategies/settings',
  strategy: (name: string) => `/strategies/${enc(name)}`,
  executionStatus: '/execution/status',
  orders: (limit = 200) => `/execution/orders?limit=${limit}`,
  killSwitch: '/execution/kill-switch',
  killSwitchRelease: '/execution/kill-switch/release',
  positions: '/positions',
  analytics: (days = 365) => `/analytics?days=${days}`,
  notifications: (limit = 100) => `/notifications?limit=${limit}`,
  notificationsRead: '/notifications/read',
  notificationsSocket: (sinceId: number | null) => `/ws/notifications${sinceId ? `?since_id=${sinceId}` : ''}`,
} as const;

export const BROKER_TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'] as const;
export type BrokerTimeframe = (typeof BROKER_TIMEFRAMES)[number];

// ---------------- writes ----------------

export const platformApi = {
  addToWatchlist: (symbol: string) => apiFetch(PLATFORM_ENDPOINTS.watchlist, { method: 'POST', body: { symbol } }),
  removeFromWatchlist: (symbol: string) => apiFetch(PLATFORM_ENDPOINTS.watchlistItem(symbol), { method: 'DELETE' }),
  setFavourite: (symbol: string, favourite: boolean) =>
    apiFetch(PLATFORM_ENDPOINTS.watchlistFavourite(symbol), { method: 'PUT', body: { favourite } }),
  setStrategyEnabled: (name: string, enabled: boolean) =>
    apiFetch(PLATFORM_ENDPOINTS.strategy(name), { method: 'PUT', body: { enabled } }),
  activateKillSwitch: (reason: string) =>
    apiFetch(PLATFORM_ENDPOINTS.killSwitch, { method: 'POST', body: { active: true, reason } }),
  releaseKillSwitch: (reason: string) =>
    apiFetch(PLATFORM_ENDPOINTS.killSwitchRelease, { method: 'POST', body: { active: false, reason } }),
  markNotificationsRead: (ids?: number[]) =>
    apiFetch(PLATFORM_ENDPOINTS.notificationsRead, { method: 'POST', body: { ids: ids ?? null } }),
  searchInstruments: (query: string, category: string | null, tradableOnly: boolean, signal?: AbortSignal) =>
    apiFetch<InstrumentSearch>(PLATFORM_ENDPOINTS.instruments(query, category, tradableOnly), { signal }),
};

// ---------------- hooks (polling, shared, paused when tab hidden) ----------------

function live(): boolean {
  return getRuntimeApiConfig().dataMode === 'live';
}

const get = <T,>(path: string) => (signal: AbortSignal) => apiFetch<T>(path, { signal });

export const useAccountSummary = () =>
  useResource<AccountSummary>('platform:account', get(PLATFORM_ENDPOINTS.accountSummary), 3_000, live());
export const useWatchlist = () =>
  useResource<WatchlistResponse>('platform:watchlist', get(PLATFORM_ENDPOINTS.watchlist), 2_000, live());
export const useCandles = (symbol: string | null, timeframe: BrokerTimeframe) =>
  useResource<CandlesResponse>(`platform:candles:${symbol}:${timeframe}`,
    get(PLATFORM_ENDPOINTS.candles(symbol ?? '', timeframe)), 5_000, live() && !!symbol);
export const useAmt = (symbol: string | null) =>
  useResource<AmtAnalysis>(`platform:amt:${symbol}`, get(PLATFORM_ENDPOINTS.amt(symbol ?? '')), 60_000, live() && !!symbol);
export const useSignals = () =>
  useResource<{ signals: Signal[]; lifecycle: string[]; risk_template: string }>(
    'platform:signals', get(PLATFORM_ENDPOINTS.signals(200)), 15_000, live());
export const useStrategySettings = () =>
  useResource<{ enabled: Record<string, boolean> }>('platform:strategy-settings', get(PLATFORM_ENDPOINTS.strategySettings), 30_000, live());
export const useExecutionStatus = () =>
  useResource<ExecutionStatus>('platform:execution', get(PLATFORM_ENDPOINTS.executionStatus), 5_000, live());
export const usePositions = () =>
  useResource<{ positions: LivePosition[]; source: string }>('platform:positions', get(PLATFORM_ENDPOINTS.positions), 3_000, live());
export const useOrders = () =>
  useResource<{ orders: OrderRecord[] }>('platform:orders', get(PLATFORM_ENDPOINTS.orders()), 10_000, live());
export const useAnalytics = () =>
  useResource<AnalyticsSummary>('platform:analytics', get(PLATFORM_ENDPOINTS.analytics()), 60_000, live());

// ---------------- formatting ----------------

export function fmtMoney(value: number | null | undefined, currency = 'USD'): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: 2 }).format(value);
}

export function fmtPrice(value: number | null | undefined, digits?: number | null): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return value.toFixed(digits ?? 5);
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').slice(0, 19) + ' UTC';
}

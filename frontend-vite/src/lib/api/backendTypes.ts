/**
 * TypeScript shapes of the FastAPI responses the dashboard reads.
 * Pinned by tests/test_frontend_contract.py on the backend side.
 */

export interface HealthSymbolReport {
  status: 'fresh' | 'stale' | 'no_data';
  last_tick_time: string | null;
  age_seconds: number | null;
  poller_status: string | null;
}

export interface HealthResponse {
  status: 'healthy' | 'degraded';
  mt5_poller: 'running' | 'stopped';
  mt5_connected: boolean;
  api: string;
  mt5: {
    poller_running: boolean;
    connected: boolean;
    last_error: string | null;
    last_connection_attempt: string | null;
  };
  market_data: {
    status: 'fresh' | 'stale' | 'no_data';
    max_tick_age_seconds: number;
    last_valid_tick_time: string | null;
    symbols: Record<string, HealthSymbolReport>;
  };
  issues: string[];
  checked_at: string;
  security?: { write_protection: 'enabled' | 'disabled' };
}

export interface Mt5SymbolStatus {
  status: string;
  last_tick_at?: string | null;
  last_tick_time: string | null;
  last_bid: number | null;
  last_ask: number | null;
  last_event_id?: number | null;
  error: string | null;
}

export interface CfdSpec {
  broker_symbol: string;
  canonical_symbol: string;
  status: 'known' | 'unknown';
  tick_size: number | null;
  point: number | null;
  digits: number | null;
  trade_mode: number | null;
  trade_mode_name: string | null;
  reason: string | null;
  read_at: string | null;
}

export interface Mt5StatusResponse {
  status: string;
  poller_running: boolean;
  connected: boolean;
  last_error: string | null;
  last_connection_attempt: string | null;
  symbols: Record<string, Mt5SymbolStatus>;
  symbol_specs: Record<string, CfdSpec>;
  checked_at: string;
}

export interface BackendAlert {
  id: number;
  created_at: string;
  symbol: string;
  market_type: string;
  strategy: string;
  direction: string | null;
  score: number | null;
  setup_quality: string | null;
  status: string;
  message: string | null;
  acknowledged_at: string | null;
  payload: Record<string, unknown>;
}

export interface AlertsResponse {
  status: string;
  count: number;
  alerts: BackendAlert[];
}

export interface StrategyAvailability {
  available: boolean;
  reason: string;
}

export interface CatalogStrategy {
  id: string;
  name: string;
  description: string;
  rules: string[];
  required_data: string[];
  requires_trade_data: boolean;
  availability: Record<string, StrategyAvailability>;
  performance: null;
  performance_note: string;
}

export interface StrategyCatalogResponse {
  status: string;
  count: number;
  strategies: CatalogStrategy[];
  note: string;
}

export interface QuoteBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  sample_count: number;
}

export interface QuoteBarsResponse {
  status: 'success' | 'no_data';
  label: string;
  broker_symbol: string;
  canonical_symbol: string;
  timeframe: string;
  window_start: string;
  window_end: string;
  count: number;
  bars: QuoteBar[];
  notes: string[];
}

export interface TpoRow {
  price_low: number;
  price_high: number;
  tpo_count: number;
  periods: string;
  in_value_area: boolean;
  is_poc: boolean;
}

export interface TpoProfile {
  status: 'ok' | 'no_data';
  rows: TpoRow[];
  total_tpo: number;
  poc: { price_low: number; price_high: number; tpo_count: number } | null;
  value_area: { val: number; vah: number; tpo_count: number; target_tpo_count: number } | null;
  session_range: { low_mid: number; high_mid: number } | null;
  initial_balance: { low: number; high: number; periods: number; complete: boolean } | null;
  last_mid: number | null;
  last_mid_location: string | null;
  coverage: {
    quotes_used: number;
    quotes_excluded: Record<string, number>;
    periods_in_session: number;
    periods_with_quotes: number;
    first_quote_time: string | null;
    last_quote_time: string | null;
    largest_gap_seconds: number | null;
  };
  parameters: { tick_size: number; row_size: number; period_minutes: number };
}

export interface TpoResponse {
  label: string;
  status: 'ok' | 'no_data' | 'unavailable';
  reason?: string;
  broker_symbol: string;
  canonical_symbol: string;
  analytical_session: {
    segment: string;
    label: string;
    session_date: string;
    start: string;
    end: string;
    timezone: string;
    note: string;
  };
  broker_trading_availability: {
    trading_hours: string;
    note: string;
    trade_mode: string | null;
  };
  instrument_spec: CfdSpec;
  notes: string[];
  profile: TpoProfile | null;
}

export interface OrderFlowSummaryResponse {
  status: string;
  symbol: string;
  market_type: string;
  order_flow_available: boolean;
  order_flow_note: string | null;
  summary: unknown;
}

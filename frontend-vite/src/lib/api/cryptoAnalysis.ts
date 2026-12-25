/**
 * Multi-instrument crypto Elliott analysis client (Slice 3). Every path is a GET in
 * backend/api_crypto_analysis.py (/api/v1/crypto/analysis) or backend/api_crypto_data.py
 * (/api/v1/crypto/data). Rows are keyed by the stable instrument ID; the exact broker symbol is shown.
 * Nothing here can run analysis, collect data, or place, check or modify an order.
 */
import { apiFetch } from './client';
import { getRuntimeApiConfig } from './config';
import { useResource } from './useBackendData';

const BASE = '/api/v1/crypto/analysis';
const DATA = '/api/v1/crypto/data';
const enc = encodeURIComponent;

export const CRYPTO_TIMEFRAMES = ['D1', 'H4', 'H1', 'M30', 'M15', 'M5', 'M1'] as const;
export type CryptoTimeframe = (typeof CRYPTO_TIMEFRAMES)[number];
export type CryptoProfile = 'CLASSIC_PROFILE' | 'MODERN_PROFILE';

// ---------------- types ----------------

export interface CryptoCount { template: string; name: string; family: string; id: string }
export interface CryptoPosition {
  stage: number; expected_legs: number; last_label: string | null; next_labels?: string[] | null; lifecycle: string;
}
export interface CryptoInvalidation { rule_id: string; level: number; side: string; basis?: string | null; reason?: string | null }
export interface CryptoConfidence {
  score: number | null; coverage: number | null; dominant: boolean; dominance_reason?: string | null; evidence?: string[];
}

export interface CryptoAnalysisRow {
  instrument_id: string;
  symbol: string;
  category: string | null;
  timeframe: string;
  status: string;
  reason: string | null;
  actionable: boolean;
  data_status: string | null;
  data_score: number | null;
  candle_time: number | null;
  knowledge_time: number | null;
  updated_at: string | null;
  snapshot_id: string | null;
  profile: CryptoProfile;
  count_status: string | null;
  count: CryptoCount | null;
  structure: 'CONFIRMED' | 'PROVISIONAL' | null;
  direction: string | null;
  position: CryptoPosition | null;
  alternatives: { template: string; name: string; stage: number; expected_legs: number; lifecycle: string; id: string; score: number | null }[];
  confidence: CryptoConfidence | null;
  invalidation: CryptoInvalidation | null;
}

export interface CryptoOverviewItem {
  instrument_id: string;
  symbol: string;
  description: string | null;
  classification: string;
  active: boolean;
  analysis_enabled: boolean;
  selection_status: string;
  health: { status: string; score: number | null } | null;
  latest_candle: { timeframe: string; time: number; open: number; high: number; low: number; close: number; freshness?: string | null; last_close_age_seconds?: number | null } | null;
  timeframes_available: string[];
  analysis: Record<string, string | null>;
  reference_timeframe: string;
  latest_scenario: CryptoAnalysisRow | null;
}

export interface CryptoMtfFrame {
  timeframe: string; status: string | null; actionable: boolean | null; direction: string | null;
  structure: string | null; count: CryptoCount | null; position: CryptoPosition | null;
  candle_time: number | null; knowledge_time: number | null;
}
export interface CryptoMtf {
  instrument_id: string; symbol: string | null; profile: CryptoProfile; frames: CryptoMtfFrame[];
  conflicts: { higher: string; lower: string; higher_direction: string; lower_direction: string }[];
  aligned: boolean; note: string;
}

export interface CryptoDetail {
  instrument: { instrument_id: string; symbol: string; description?: string | null; classification: string; active: boolean; analysis_enabled: boolean; selection_status: string; contract: Record<string, unknown> };
  health: { status: string; score: number | null } | null;
  data_streams: { timeframe: string; status: string; score: number | null }[];
  analysis: CryptoAnalysisRow[];
  mtf: CryptoMtf;
}

export interface CryptoCandle { time: number; open: number; high: number; low: number; close: number }
export interface CryptoHistoryItem {
  snapshot_id: string; knowledge_time: number | null; source_end: number | null; analysis_status: string;
  actionable: boolean; created_at: string;
}
export interface CryptoScenarioRevision {
  revision_id: string; scenario_id: string; snapshot_id: string; timeframe: string; profile: string; role: string;
  status: string; knowledge_time: number | null; created_at: string; payload: { bias?: string; template?: string; name?: string };
}
export interface CryptoAlert {
  id: number; category: string; severity: string; symbol: string | null; timeframe: string | null; profile: string | null;
  title: string; message: string; state: string; created_at: string; instrument_id: string | null;
}
export interface CryptoEvent { id: number; instrument_id: string; symbol: string; timeframe: string | null; kind: string; detail: Record<string, unknown>; at: string }

// ---------------- endpoints (all GET) ----------------

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${enc(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export const CRYPTO_ENDPOINTS = {
  overview: (profile: CryptoProfile, reference_timeframe = 'H1') => `${BASE}/overview${qs({ profile, reference_timeframe })}`,
  scanner: (p: { timeframe?: string; search?: string; status?: string; profile: CryptoProfile; actionable?: boolean; direction?: string; limit?: number; offset?: number }) =>
    `${BASE}/scanner${qs(p)}`,
  detail: (id: string, profile: CryptoProfile) => `${BASE}/${enc(id)}${qs({ profile })}`,
  mtf: (id: string, profile: CryptoProfile) => `${BASE}/${enc(id)}/mtf${qs({ profile })}`,
  snapshot: (id: string, tf: string) => `${BASE}/${enc(id)}/${enc(tf)}/snapshot`,
  history: (id: string, tf: string, limit = 50) => `${BASE}/${enc(id)}/${enc(tf)}/history${qs({ limit })}`,
  scenarios: (id: string, timeframe?: string) => `${BASE}/${enc(id)}/scenarios${qs({ timeframe })}`,
  alerts: (id: string) => `${BASE}/${enc(id)}/alerts`,
  events: (id: string) => `${BASE}/${enc(id)}/events`,
  candles: (id: string, timeframe: string, limit = 300) => `${DATA}/${enc(id)}/candles${qs({ timeframe, limit })}`,
};

// ---------------- hooks ----------------

function live(): boolean {
  return getRuntimeApiConfig().dataMode === 'live';
}

export function useCryptoOverview(profile: CryptoProfile, referenceTimeframe: string) {
  const url = CRYPTO_ENDPOINTS.overview(profile, referenceTimeframe);
  return useResource<{ total: number; items: CryptoOverviewItem[] }>(`ca-ov|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live());
}
export function useCryptoScanner(p: Parameters<typeof CRYPTO_ENDPOINTS.scanner>[0]) {
  const url = CRYPTO_ENDPOINTS.scanner(p);
  return useResource<{ total: number; items: CryptoAnalysisRow[] }>(`ca-scan|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live());
}
export function useCryptoDetail(id: string | null, profile: CryptoProfile) {
  const url = id ? CRYPTO_ENDPOINTS.detail(id, profile) : '';
  return useResource<CryptoDetail>(`ca-detail|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live() && !!id);
}
export function useCryptoCandles(id: string | null, timeframe: string) {
  const url = id ? CRYPTO_ENDPOINTS.candles(id, timeframe) : '';
  return useResource<{ items: CryptoCandle[] }>(`ca-candles|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live() && !!id);
}
export function useCryptoHistory(id: string | null, timeframe: string) {
  const url = id ? CRYPTO_ENDPOINTS.history(id, timeframe) : '';
  return useResource<{ items: CryptoHistoryItem[] }>(`ca-hist|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live() && !!id);
}
export function useCryptoScenarios(id: string | null, timeframe: string) {
  const url = id ? CRYPTO_ENDPOINTS.scenarios(id, timeframe) : '';
  return useResource<{ items: CryptoScenarioRevision[] }>(`ca-scen|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live() && !!id);
}
export function useCryptoAlerts(id: string | null) {
  const url = id ? CRYPTO_ENDPOINTS.alerts(id) : '';
  return useResource<{ total: number; items: CryptoAlert[] }>(`ca-alerts|${url}`, (s) => apiFetch(url, { signal: s }), 30_000, live() && !!id);
}
export function useCryptoEvents(id: string | null) {
  const url = id ? CRYPTO_ENDPOINTS.events(id) : '';
  return useResource<{ items: CryptoEvent[] }>(`ca-events|${url}`, (s) => apiFetch(url, { signal: s }), 60_000, live() && !!id);
}

// ---------------- pure helpers (unit-tested) ----------------

/** Analysis status → display group. Only ANALYSED and UNCHANGED-actionable streams are 'ok'. */
export function analysisGroup(status: string | null | undefined, actionable?: boolean | null): 'ok' | 'wait' | 'bad' | 'off' {
  switch (status) {
    case 'ANALYSED':
      return 'ok';
    case 'UNCHANGED':
      return actionable ? 'ok' : 'wait';
    case 'ANALYSED_NOT_ACTIONABLE':
    case 'INSUFFICIENT_DATA':
      return 'wait';
    case 'QUALITY_REJECTED':
    case 'DATA_UNAVAILABLE':
    case 'ERROR':
      return 'bad';
    default:
      return 'off';
  }
}

const STATUS_TEXT: Record<string, string> = {
  ANALYSED: 'Analysed',
  ANALYSED_NOT_ACTIONABLE: 'Analysed · not actionable',
  UNCHANGED: 'Unchanged',
  INSUFFICIENT_DATA: 'Insufficient data',
  QUALITY_REJECTED: 'Quality rejected',
  DATA_UNAVAILABLE: 'Data unavailable',
  NOT_ANALYSED: 'Not analysed',
  ERROR: 'Error',
};

export function analysisText(status: string | null | undefined): string {
  if (!status) return 'Not analysed';
  return STATUS_TEXT[status] ?? status;
}

export function positionText(p: CryptoPosition | null | undefined): string {
  if (!p) return '—';
  const last = p.last_label ? ` · wave ${p.last_label}` : '';
  return `${p.stage}/${p.expected_legs}${last}`;
}

export function countText(c: CryptoCount | null | undefined): string {
  return c ? `${c.template} ${c.name}` : '—';
}

export function invalidationText(i: CryptoInvalidation | null | undefined, digits?: number): string {
  if (!i || i.level === null || i.level === undefined) return '—';
  const lvl = digits !== undefined ? i.level.toFixed(digits) : String(i.level);
  return `${i.side} ${lvl} (${i.rule_id})`;
}

export function fmtTime(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—';
  return `${new Date(seconds * 1000).toISOString().slice(0, 16).replace('T', ' ')} UTC`;
}

export function fmtScore(v: number | null | undefined): string {
  return v === null || v === undefined ? '—' : v.toFixed(1);
}

/** Conflict labels for the MTF summary: never reconciled, only listed. */
export function conflictText(m: Pick<CryptoMtf, 'conflicts' | 'aligned' | 'frames'>): string {
  if (!m.frames.some((f) => f.direction)) return 'No directional context yet';
  if (m.aligned) return 'All analysed timeframes agree';
  return `${m.conflicts.length} timeframe conflict${m.conflicts.length === 1 ? '' : 's'} (reported, not reconciled)`;
}

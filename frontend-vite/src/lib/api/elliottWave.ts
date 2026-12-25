/**
 * Elliott Wave Intelligence API client (analysis only). Every path exists in
 * backend/api_elliott_wave.py under /api/v1/elliott-wave. Nothing here can
 * place, check or modify an order.
 */
import { apiFetch } from './client';
import { getRuntimeApiConfig } from './config';
import { useResource } from './useBackendData';

const BASE = '/api/v1/elliott-wave';
const enc = encodeURIComponent;

export type EwProfile = 'CLASSIC_PROFILE' | 'MODERN_PROFILE';
export const EW_PROFILES: EwProfile[] = ['CLASSIC_PROFILE', 'MODERN_PROFILE'];
export const EW_TIMEFRAMES = ['MN1', 'W1', 'D1', 'H4', 'H1', 'M30', 'M15', 'M5', 'M1'] as const;
export type EwTimeframe = (typeof EW_TIMEFRAMES)[number];
export const EW_ALERT_CATEGORIES = [
  'PATTERN_FORMATION', 'WAVE_CONFIRMATION', 'INVALIDATION', 'FIBONACCI_ZONE', 'CHANNEL', 'SCENARIO',
  'RESEARCH_SETUP', 'DATA_HEALTH', 'COVERAGE',
] as const;

// ---------------- types ----------------

export interface EwStatus {
  mode: 'ANALYSIS_ONLY';
  engine_version: string;
  feature_enabled: boolean;
  scanner_enabled: boolean;
  scanner: { state: string; run_id?: string; done?: number; total?: number };
  mt5: { state: string; build?: number; reason?: string; note?: string };
  symbol_select_allowed: boolean;
  rulebook_problems: string[];
  config: { timeframes: string[]; history_bars: number; batch_size: number };
}

export interface EwCoverage {
  total_discovered: number;
  eligible: number;
  analysed: number;
  analysing: number;
  waiting: number;
  insufficient_history: number;
  unavailable: number;
  selection_required: number;
  ambiguous: number;
  excluded: number;
  failed: number;
  stale_streams: number;
  coverage_pct: number | null;
  by_category: Record<string, Record<string, number | null>>;
  by_timeframe: Record<string, Record<string, number | null>>;
  alias_conflicts: Record<string, string[]>;
  last_discovery: { at: number; received: number; complete: boolean; note?: string | null } | null;
}

export interface EwScannerRow {
  symbol: string;
  category: string;
  instrument_state: string;
  instrument_reason?: string | null;
  timeframe: string | null;
  stream_state: string | null;
  stream_reason?: string | null;
  last_bar?: number | null;
  stale?: boolean | null;
  /** Phase 3 backend freshness: LIVE, FRESH, DELAYED, STALE, MARKET_CLOSED, UNKNOWN_OFFSET, NO_QUOTE, NOT_CHECKED. */
  freshness?: string | null;
  lag_bars?: number | null;
  quote_age_seconds?: number | null;
  time_basis?: string | null;
  coverage?: number | null;
  last_analysis_at?: string | null;
  snapshot_id?: string | null;
  profile: EwProfile;
  count_status?: string;
  count_dominant?: boolean;
  count_template?: string | null;
  count_name?: string | null;
  count_scale?: string | null;
  count_direction?: string | null;
  count_stage?: string | null;
  count_alternates?: number;
  count_zone?: [string, string] | null;
  count_invalidation?: { rule_id: string; level: number; side: string } | null;
  count_score?: number | null;
}

export interface EwPage<T> { total: number; items: T[]; limit?: number; offset?: number }

export interface EwFinding {
  rule_id: string;
  evidence_class: string;
  decision: 'PASS' | 'FAIL' | 'PENDING' | 'DISPUTED' | 'NOT_APPLICABLE';
  reason: string;
  pages?: string;
}

export interface EwLabel { label: string; pivot_id: string; price: number; index: number; time: number | null; status?: string }

export interface EwCandidate {
  id: string;
  profile: EwProfile;
  template: string;
  name: string;
  family: string;
  scale: string;
  stage: number;
  expected_legs: number;
  direction_first_leg: 'UP' | 'DOWN';
  lifecycle: string;
  certainty: string;
  labels: EwLabel[];
  next_labels: string[];
  findings: EwFinding[];
  children: ({ status: string; observed_legs: number | null; witnesses?: string[]; disputed?: string[] } | null)[];
  invalidations: { rule_id: string; level: number | null; side: string; comparator: string; reason: string }[];
  rank: { score: number | null; coverage: number | null; observed: number | null; verified_constraints?: number };
  knowledge_index: number;
  pages: string;
  disputed_alternatives?: string[];
  unranked?: boolean;
  degree?: { scale: string; relative_ordinal: number | null; absolute_degree: null; note: string };
  research_setup?: { outcome: string; reason: string; mode: string; branch?: string | null } | null;
  channel_breaks?: { channel_id: string; construction: string; events: { type: string; side: string; index: number }[] }[];
}

/**
 * Every source-conflict tag attached to a count (template-level alternatives and children
 * supported only by a disputed interpretation). A non-empty list means the count is a
 * disputed interpretation: unranked and never a valid confirmed count.
 */
export function disputedTags(c: Pick<EwCandidate, 'disputed_alternatives' | 'children'>): string[] {
  const tags = [...(c.disputed_alternatives ?? [])];
  for (const ch of c.children ?? []) for (const t of ch?.disputed ?? []) tags.push(t);
  return Array.from(new Set(tags));
}

export function isDisputedInterpretation(c: Pick<EwCandidate, 'certainty' | 'disputed_alternatives' | 'children' | 'unranked'>): boolean {
  return c.certainty === 'DISPUTED' || Boolean(c.unranked) || disputedTags(c).length > 0;
}

export interface EwZone { evidence_id: string; row: string; ratio: string; low: string; high: string; target_raw: string; target_display: string }

export interface EwScenario {
  scenario_id: string;
  count_id: string;
  profile: EwProfile;
  role: string;
  bias: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
  status: string;
  template: string;
  name: string;
  scale: string;
  next_label: string | null;
  projected_sequence: string[];
  anchor: { label: string; price: number; index: number; time: number | null };
  path: { step: number; label: string; kind: string; zones: EwZone[]; horizon: { bars_min: number | null; bars_max: number | null; approx_time_min?: number; approx_time_max?: number } }[];
  channels: { channel_id: string; construction: string; points: { index: number; base?: number; far?: number; line?: number }[] }[];
  confirmation: { condition: string; level: number | null; side: string | null }[];
  invalidation: { rule_id: string; level: number | null; side: string }[];
  partial_warnings: { warning: string; level: number; side: string; meaning: string }[];
  revision_digest: string;
  assumptions: string[];
}

export interface EwProfileResult {
  profile: EwProfile;
  status: 'INSUFFICIENT_DATA' | 'NO_VALID_COUNT' | 'UNCERTAIN' | 'VIABLE' | 'DOMINANT';
  status_reason: string;
  dominance: { dominant: boolean; reason: string };
  primary: EwCandidate | null;
  alternates: EwCandidate[];
  scenarios: EwScenario[];
  summary: string;
  search_limited: boolean;
  disputed: EwCandidate[];
  invalidated: EwCandidate[];
}

export interface EwSnapshot {
  snapshot_id: string;
  schema_version: string;
  engine_version: string;
  mode: string;
  source_kind: string;
  time_basis: string;
  knowledge_time: number | null;
  source_end: number | null;
  bar_count: number;
  stream: { symbol: string; timeframe: string; category: string };
  instrument: { tick_size: number; digits?: number | null };
  quality: Record<string, unknown>;
  scales: Record<string, { pivots: { id: string; kind: string; index: number; price: number; time: number | null }[]; provisional: { kind: string; index: number; price: number } | null; preview: unknown }>;
  profiles: Record<EwProfile, EwProfileResult>;
  comparison: { pairs: { left: string | null; right: string | null; class: string; explanation: string }[]; note: string };
  chart: { bars: { i: number; t: number; o: number; h: number; l: number; c: number }[] };
}

export interface EwMtfRow {
  timeframe: string;
  state: string;
  reason?: string;
  count?: string | null;
  name?: string | null;
  scale?: string | null;
  direction?: string | null;
  stage?: string | null;
  alternates?: number;
  last_completed_bar?: number | null;
  stale?: boolean | null;
  coverage?: number | null;
  links?: { state: string; higher_timeframe: string; reason: string }[];
}

export interface EwAlert {
  id: number;
  category: string;
  severity: 'info' | 'success' | 'warning' | 'critical';
  symbol: string | null;
  timeframe: string | null;
  profile: string | null;
  snapshot_id: string | null;
  scenario_id: string | null;
  condition: string;
  title: string;
  message: string;
  preview: boolean;
  created_at: string;
  state: 'NEW' | 'READ' | 'ACKNOWLEDGED' | 'SNOOZED' | 'RESOLVED' | 'BASELINE' | 'EXPIRED' | 'SUPERSEDED';
  delivery_state: string;
  repeat_count: number;
  /** Phase 2: 1 = urgent (invalidation, data integrity), 2 = important, 3 = informational. */
  priority?: number;
  expires_at?: string | null;
  baseline?: number | boolean;
}

// ---------------- endpoints ----------------

function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => `${k}=${enc(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export const EW_ENDPOINTS = {
  status: `${BASE}/status`,
  coverage: `${BASE}/scanner/coverage`,
  scannerStatus: `${BASE}/scanner/status`,
  scannerRun: `${BASE}/scanner/run`,
  results: (p: { search?: string; category?: string; timeframe?: string; profile?: EwProfile; direction?: string; state?: string; limit?: number; offset?: number }) =>
    `${BASE}/scanner/results${qs(p)}`,
  analysis: (symbol: string, timeframe: string, snapshotId?: string) =>
    `${BASE}/analysis/${enc(symbol)}/${enc(timeframe)}${qs({ snapshot_id: snapshotId })}`,
  history: (symbol: string, timeframe: string) => `${BASE}/analysis/${enc(symbol)}/${enc(timeframe)}/history`,
  mtf: (symbol: string, profile: EwProfile) => `${BASE}/mtf/${enc(symbol)}${qs({ profile })}`,
  scenarios: (symbol: string, timeframe?: string, profile?: EwProfile) => `${BASE}/scenarios${qs({ symbol, timeframe, profile })}`,
  revisions: (scenarioId: string) => `${BASE}/scenarios/${enc(scenarioId)}/revisions`,
  alerts: (p: { category?: string; symbol?: string; state?: string; unread_only?: boolean; include_preview?: boolean; limit?: number; active_only?: boolean; priority_max?: number }) =>
    `${BASE}/alerts${qs(p)}`,
  alertAction: (action: 'read' | 'acknowledge' | 'snooze' | 'resolve') => `${BASE}/alerts/${action}`,
  diagnostics: `${BASE}/diagnostics`,
};

export const ewActions = {
  runScan: (full = false) => apiFetch<{ ok: boolean }>(EW_ENDPOINTS.scannerRun, { method: 'POST', body: { discover: true, full } }),
  alertAction: (action: 'read' | 'acknowledge' | 'resolve', ids: number[]) =>
    apiFetch<{ updated: number }>(EW_ENDPOINTS.alertAction(action), { method: 'POST', body: { ids } }),
  snooze: (ids: number[], minutes: number) =>
    apiFetch<{ updated: number }>(EW_ENDPOINTS.alertAction('snooze'), { method: 'POST', body: { ids, minutes } }),
};

// ---------------- hooks ----------------

function live(): boolean {
  return getRuntimeApiConfig().dataMode === 'live';
}

export function useEwStatus() {
  return useResource<EwStatus>('ew-status', (signal) => apiFetch(EW_ENDPOINTS.status, { signal }), 15_000, live());
}
export function useEwCoverage() {
  return useResource<EwCoverage>('ew-coverage', (signal) => apiFetch(EW_ENDPOINTS.coverage, { signal }), 30_000, live());
}
export function useEwResults(p: Parameters<typeof EW_ENDPOINTS.results>[0]) {
  const url = EW_ENDPOINTS.results(p);
  return useResource<EwPage<EwScannerRow>>(`ew-results|${url}`, (signal) => apiFetch(url, { signal }), 30_000, live());
}
export function useEwSnapshot(symbol: string | null, timeframe: string) {
  const url = symbol ? EW_ENDPOINTS.analysis(symbol, timeframe) : '';
  return useResource<EwSnapshot>(`ew-snap|${url}`, (signal) => apiFetch(url, { signal }), 30_000, live() && !!symbol);
}
export function useEwMtf(symbol: string | null, profile: EwProfile) {
  const url = symbol ? EW_ENDPOINTS.mtf(symbol, profile) : '';
  return useResource<{ rows: EwMtfRow[]; note: string }>(`ew-mtf|${url}`, (signal) => apiFetch(url, { signal }), 30_000, live() && !!symbol);
}
export function useEwAlerts(p: Parameters<typeof EW_ENDPOINTS.alerts>[0]) {
  const url = EW_ENDPOINTS.alerts(p);
  return useResource<EwPage<EwAlert> & { unread: number }>(`ew-alerts|${url}`, (signal) => apiFetch(url, { signal }), 20_000, live());
}
export function useEwDiagnostics(enabled: boolean) {
  return useResource<Record<string, unknown> & { coverage: EwCoverage; limitations: string[]; problem_streams: { stream_key: string; state: string; reason: string | null }[]; instrument_events: { symbol: string; event: string; created_at: string }[] }>(
    'ew-diag', (signal) => apiFetch(EW_ENDPOINTS.diagnostics, { signal }), 60_000, live() && enabled);
}

// ---------------- pure helpers (unit-tested) ----------------

export function profileLabel(p: string): string {
  return p === 'CLASSIC_PROFILE' ? 'Classic' : p === 'MODERN_PROFILE' ? 'Modern' : p;
}

export function fmtPct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined || Number.isNaN(v) ? '—' : `${v.toFixed(digits)}%`;
}

export function fmtLevel(v: number | string | null | undefined, digits?: number | null): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'string' ? Number(v) : v;
  if (!Number.isFinite(n)) return '—';
  return digits !== null && digits !== undefined ? n.toFixed(digits) : String(n);
}

export function fmtUtc(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—';
  return new Date(seconds * 1000).toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
}

/** Text label for a direction; never colour-only. */
export function directionText(bias: string | null | undefined): string {
  switch ((bias ?? '').toUpperCase()) {
    case 'BULLISH': case 'UP': return '▲ Bullish';
    case 'BEARISH': case 'DOWN': return '▼ Bearish';
    case 'NEUTRAL': return '◆ Neutral';
    default: return '— None';
  }
}

export type Freshness = 'live' | 'fresh' | 'delayed' | 'stale' | 'closed' | 'unknown';

/**
 * Display freshness from the backend's freshness state. A bare ``stale: false`` is NOT evidence of
 * fresh data (a closed market also has it), so without an explicit backend state the result is
 * 'unknown' unless the data is known stale. Never shows stale, closed or unverified data as live.
 */
export function freshness(row: Pick<EwScannerRow, 'stale' | 'stream_state'> & { freshness?: string | null }): Freshness {
  if (row.stream_state !== 'ANALYSED') return 'unknown';
  switch ((row.freshness ?? '').toUpperCase()) {
    case 'LIVE': return 'live';
    case 'FRESH': return 'fresh';
    case 'DELAYED': return 'delayed';
    case 'STALE': return 'stale';
    case 'MARKET_CLOSED': return 'closed';
    case 'UNKNOWN_OFFSET': case 'NO_QUOTE': case 'NOT_CHECKED': return 'unknown';
    default: return row.stale === true ? 'stale' : 'unknown';
  }
}

const FRESHNESS_TEXT: Record<Freshness, string> = {
  live: '● Live (advancing)',
  fresh: '○ Current (not advancing)',
  delayed: '◐ Delayed',
  stale: '✕ Stale',
  closed: '■ Market closed (historical)',
  unknown: '? Unknown',
};

/** Text label, never colour-only. ``unknown`` explains why when the broker offset is not configured. */
export function freshnessText(row: Pick<EwScannerRow, 'stale' | 'stream_state'> & { freshness?: string | null }): string {
  const f = freshness(row);
  if (f === 'unknown' && (row.freshness ?? '').toUpperCase() === 'UNKNOWN_OFFSET') return '? Unknown (broker UTC offset not set)';
  return FRESHNESS_TEXT[f];
}

const STATE_GROUP: Record<string, 'ok' | 'wait' | 'bad' | 'off'> = {
  ANALYSED: 'ok', ELIGIBLE: 'wait', DISCOVERED: 'wait', ANALYSING: 'wait', WAITING_FOR_HISTORY: 'wait',
  NO_LIVE_QUOTE: 'wait', MARKET_CLOSED: 'wait', INSUFFICIENT_HISTORY: 'bad', SELECTION_REQUIRED: 'bad',
  UNMAPPED: 'bad', AMBIGUOUS: 'bad', UNAVAILABLE: 'bad', ERROR: 'bad', EXCLUDED: 'off',
};

export function stateGroup(state: string | null | undefined): 'ok' | 'wait' | 'bad' | 'off' {
  return (state && STATE_GROUP[state]) || 'wait';
}

export function stateText(state: string | null | undefined): string {
  if (!state) return 'Not scanned';
  return state.charAt(0) + state.slice(1).toLowerCase().replace(/_/g, ' ');
}

export function decisionCounts(findings: EwFinding[]): Record<EwFinding['decision'], number> {
  const out = { PASS: 0, FAIL: 0, PENDING: 0, DISPUTED: 0, NOT_APPLICABLE: 0 };
  for (const f of findings) out[f.decision] += 1;
  return out;
}

export function zoneText(zone: [string, string] | null | undefined): string {
  if (!zone) return '—';
  return `${zone[0]} – ${zone[1]}`;
}

export function horizonText(h: { bars_min: number | null; bars_max: number | null } | undefined): string {
  if (!h || h.bars_min === null || h.bars_max === null) return 'No horizon';
  return `${h.bars_min}–${h.bars_max} bars`;
}

export const EW_ALERT_VIEWS: { value: string; label: string; state?: string; active_only: boolean }[] = [
  { value: 'active', label: 'Active', active_only: true },
  { value: 'BASELINE', label: 'Baseline (first scan, not notified)', state: 'BASELINE', active_only: false },
  { value: 'SUPERSEDED', label: 'Superseded (count or scenario invalidated)', state: 'SUPERSEDED', active_only: false },
  { value: 'EXPIRED', label: 'Expired', state: 'EXPIRED', active_only: false },
  { value: 'RESOLVED', label: 'Resolved', state: 'RESOLVED', active_only: false },
  { value: 'all', label: 'Full history', active_only: false },
];

export function priorityText(p: number | null | undefined): string {
  switch (p) {
    case 1: return 'P1 urgent';
    case 2: return 'P2 important';
    case 3: return 'P3 info';
    default: return 'P? unclassified';
  }
}

const ALERT_STATE_TEXT: Record<string, string> = {
  NEW: 'New', READ: 'Read', ACKNOWLEDGED: 'Acknowledged', SNOOZED: 'Snoozed', RESOLVED: 'Resolved',
  BASELINE: 'Baseline: condition already present at the first scan; not notified',
  EXPIRED: 'Expired: lifetime elapsed', SUPERSEDED: 'Superseded: its count or scenario was invalidated',
};

export function alertStateText(state: string): string {
  return ALERT_STATE_TEXT[state] ?? stateText(state);
}

/** Operator actions apply only to alerts that are still active. */
export function alertIsActionable(state: string): boolean {
  return state === 'NEW' || state === 'READ' || state === 'ACKNOWLEDGED' || state === 'SNOOZED';
}

/** Map price range to SVG y; guards a flat range. */
export function scaleY(price: number, lo: number, hi: number, height: number, pad = 8): number {
  const span = hi - lo || 1;
  return pad + (1 - (price - lo) / span) * (height - 2 * pad);
}

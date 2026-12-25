import test from 'node:test';
import assert from 'node:assert/strict';

import { ApiError, apiFetch } from './client';
import { ENDPOINTS, normaliseDataMode, setRuntimeApiConfig, getRuntimeApiConfig } from './config';
import type { BackendAlert, HealthResponse, Mt5StatusResponse } from './backendTypes';
import {
  classifyFreshness,
  emaOfCloses,
  formatAge,
  formatQuotePrice,
  summariseConnection,
  tickAgeSeconds,
  toChartCandles,
  toLiveQuote,
  toStrategyAlert,
} from './mappers';
import { createResourceStore, type Scheduler } from './resourceStore';
import { defaultSessionDate } from './sessionDates';
import { brokerSymbolFor, displaySymbolFor, SYMBOL_MAP } from './symbols';

const NOW = Date.parse('2026-03-04T15:00:00Z');

function health(overrides: Partial<HealthResponse> = {}): HealthResponse {
  return {
    status: 'healthy',
    mt5_poller: 'running',
    mt5_connected: true,
    api: 'ok',
    mt5: { poller_running: true, connected: true, last_error: null, last_connection_attempt: null },
    market_data: { status: 'fresh', max_tick_age_seconds: 60, last_valid_tick_time: null, symbols: {} },
    issues: [],
    checked_at: '2026-03-04T15:00:00Z',
    ...overrides,
  };
}

function mt5Status(symbols: Mt5StatusResponse['symbols'], specs: Mt5StatusResponse['symbol_specs'] = {}): Mt5StatusResponse {
  return {
    status: 'success',
    poller_running: true,
    connected: true,
    last_error: null,
    last_connection_attempt: null,
    symbols,
    symbol_specs: specs,
    checked_at: '2026-03-04T15:00:00Z',
  };
}

// --------------------------------------------------
// SYMBOLS
// --------------------------------------------------

test('display symbols map to the MT5 CFD broker symbols, never futures', () => {
  assert.equal(brokerSymbolFor('NAS100'), 'USTEC');
  assert.equal(brokerSymbolFor('US30'), 'US30');
  assert.equal(SYMBOL_MAP.NAS100.canonicalSymbol, 'NASDAQ_CFD');
  assert.equal(SYMBOL_MAP.US30.canonicalSymbol, 'US30_CFD');
});

test('backend symbols map back to display symbols', () => {
  for (const s of ['USTEC', 'ustec', 'USTECH100M', 'NASDAQ_CFD']) assert.equal(displaySymbolFor(s), 'NAS100');
  for (const s of ['US30', 'US30M', 'US30_CFD']) assert.equal(displaySymbolFor(s), 'US30');
  assert.equal(displaySymbolFor('NQ'), null);
  assert.equal(displaySymbolFor('YM'), null);
});

// --------------------------------------------------
// CONFIG
// --------------------------------------------------

test('data mode defaults to live; legacy "fastapi" means live', () => {
  assert.equal(normaliseDataMode(undefined), 'live');
  assert.equal(normaliseDataMode('fastapi'), 'live');
  assert.equal(normaliseDataMode('live'), 'live');
  assert.equal(normaliseDataMode('mock'), 'mock');
});

test('endpoints are the real FastAPI routes', () => {
  assert.equal(ENDPOINTS.quoteBars('USTEC', '5m', 50), '/market-data/quote-bars/USTEC?timeframe=5m&limit=50');
  assert.equal(ENDPOINTS.tpo('US30', 'new_york_rth', '2026-03-04'),
    '/market-profile/tpo/US30?segment=new_york_rth&session_date=2026-03-04');
  assert.equal(ENDPOINTS.orderFlowSummary('NASDAQ_CFD'), '/order-flow/summary/NASDAQ_CFD?market_type=cfd');
  const all = JSON.stringify([
    ENDPOINTS.health, ENDPOINTS.mt5Status, ENDPOINTS.alerts(), ENDPOINTS.strategyCatalog,
    ENDPOINTS.quoteBars('X', 'Y'), ENDPOINTS.tpo('X', 'Y'), ENDPOINTS.orderFlowSummary('X'),
  ]);
  assert.equal(all.includes('/api/v1'), false);
});

// --------------------------------------------------
// FRESHNESS AND LIVE QUOTES
// --------------------------------------------------

test('freshness classification', () => {
  assert.equal(classifyFreshness(null), 'no_data');
  assert.equal(classifyFreshness(0), 'fresh');
  assert.equal(classifyFreshness(60), 'fresh');
  assert.equal(classifyFreshness(60.1), 'stale');
  assert.equal(tickAgeSeconds('2026-03-04T14:59:30Z', NOW), 30);
  assert.equal(tickAgeSeconds('garbage', NOW), null);
});

test('live quote is built from MT5 status with spec digits', () => {
  const quote = toLiveQuote(
    'NAS100',
    mt5Status(
      { USTEC: { status: 'receiving', last_tick_time: '2026-03-04T14:59:50Z', last_bid: 18000.1, last_ask: 18000.6, error: null } },
      { USTEC: { broker_symbol: 'USTEC', canonical_symbol: 'NASDAQ_CFD', status: 'known', tick_size: 0.1, point: 0.1,
        digits: 1, trade_mode: 4, trade_mode_name: 'full', reason: null, read_at: null } },
    ),
    health(),
    NOW,
  );

  assert.equal(quote.brokerSymbol, 'USTEC');
  assert.equal(quote.bid, 18000.1);
  assert.equal(quote.ask, 18000.6);
  assert.ok(Math.abs(quote.spread! - 0.5) < 1e-9);
  assert.equal(quote.freshness, 'fresh');
  assert.equal(quote.ageSeconds, 10);
  assert.equal(quote.digits, 1);
});

test('stale quote is flagged, not hidden', () => {
  const quote = toLiveQuote(
    'US30',
    mt5Status({ US30: { status: 'receiving', last_tick_time: '2026-03-04T14:50:00Z', last_bid: 44000, last_ask: 44002, error: null } }),
    health(),
    NOW,
  );

  assert.equal(quote.freshness, 'stale');
  assert.equal(quote.bid, 44000);
  assert.equal(quote.digits, null); // spec unknown: no guessed precision
});

test('missing, crossed or invalid quotes produce no prices', () => {
  const none = toLiveQuote('NAS100', null, null, NOW);
  assert.equal(none.bid, null);
  assert.equal(none.freshness, 'no_data');

  const crossed = toLiveQuote(
    'NAS100',
    mt5Status({ USTEC: { status: 'receiving', last_tick_time: '2026-03-04T14:59:59Z', last_bid: 101, last_ask: 100, error: null } }),
    health(),
    NOW,
  );
  assert.equal(crossed.bid, null);
  assert.equal(crossed.mid, null);
  assert.equal(crossed.freshness, 'no_data');

  const nan = toLiveQuote(
    'NAS100',
    mt5Status({ USTEC: { status: 'error', last_tick_time: null, last_bid: Number.NaN, last_ask: null, error: 'x' } }),
    health(),
    NOW,
  );
  assert.equal(nan.bid, null);
  assert.equal(nan.error, 'x');
});

// --------------------------------------------------
// CONNECTION SUMMARY
// --------------------------------------------------

test('connection summary states', () => {
  assert.equal(summariseConnection(null, null, true).state, 'mock');
  assert.equal(summariseConnection(null, 'offline', false).state, 'backend_unreachable');
  assert.equal(summariseConnection(null, null, false).state, 'loading');
  assert.equal(
    summariseConnection(health({ mt5: { poller_running: true, connected: false, last_error: 'down', last_connection_attempt: null } }), null, false).state,
    'mt5_disconnected',
  );
  assert.equal(
    summariseConnection(health({ market_data: { status: 'stale', max_tick_age_seconds: 60, last_valid_tick_time: null, symbols: {} } }), null, false).state,
    'stale',
  );
  assert.equal(summariseConnection(health(), null, false).label, 'Live MT5');
});

test('mock mode is never labelled live', () => {
  const summary = summariseConnection(health(), null, true);
  assert.equal(summary.state, 'mock');
  assert.match(summary.detail, /Not live/);
});

// --------------------------------------------------
// ALERTS
// --------------------------------------------------

test('backend alert maps to view model', () => {
  const alert: BackendAlert = {
    id: 7, created_at: '2026-03-04T15:00:00Z', symbol: 'NQ', market_type: 'futures',
    strategy: 'mean_reversion', direction: 'bullish', score: 82, setup_quality: 'high',
    status: 'new', message: 'Setup', acknowledged_at: null,
    payload: { source: 'automatic_strategy_evaluation' },
  };

  const view = toStrategyAlert(alert);

  assert.equal(view.id, '7');
  assert.equal(view.strategy, 'Mean Reversion');
  assert.equal(view.direction, 'bullish');
  assert.equal(view.symbol, null); // NQ futures is not a dashboard CFD symbol
  assert.equal(view.acknowledged, false);
  assert.equal(view.isTestAlert, false);
});

test('test alerts are recognised', () => {
  const view = toStrategyAlert({
    id: 1, created_at: '', symbol: 'NQ', market_type: 'futures', strategy: 'test_strategy',
    direction: null, score: null, setup_quality: null, status: 'acknowledged', message: null,
    acknowledged_at: '2026-03-04', payload: { source: 'manual_test_endpoint' },
  });
  assert.equal(view.isTestAlert, true);
  assert.equal(view.acknowledged, true);
  assert.equal(view.direction, null);
});

// --------------------------------------------------
// CHART CANDLES AND EMA
// --------------------------------------------------

test('quote bars become sorted, de-duplicated candles; invalid bars dropped', () => {
  const candles = toChartCandles([
    { time: '2026-03-04T15:01:00Z', open: 2, high: 3, low: 1, close: 2, sample_count: 1 },
    { time: '2026-03-04T15:00:00Z', open: 1, high: 2, low: 1, close: 2, sample_count: 1 },
    { time: '2026-03-04T15:00:00Z', open: 1, high: 2, low: 1, close: 2, sample_count: 1 },
    { time: 'bad', open: 1, high: 1, low: 1, close: 1, sample_count: 1 },
    { time: '2026-03-04T15:02:00Z', open: Number.NaN, high: 1, low: 1, close: 1, sample_count: 1 },
  ]);

  assert.deepEqual(candles.map((c) => c.time), [NOW / 1000, NOW / 1000 + 60]);
  assert.equal('volume' in candles[0], false);
});

test('EMA needs a full period and matches hand calculation', () => {
  const candles = [1, 2, 3, 4].map((close, i) => ({ time: i, open: close, high: close, low: close, close }));
  assert.deepEqual(emaOfCloses(candles, 5), []);

  const ema = emaOfCloses(candles, 3); // seed (1+2+3)/3 = 2, then 4*0.5 + 2*0.5 = 3
  assert.deepEqual(ema, [{ time: 2, value: 2 }, { time: 3, value: 3 }]);
});

// --------------------------------------------------
// FORMATTING
// --------------------------------------------------

test('formatting never invents values', () => {
  assert.equal(formatQuotePrice(null, 2), '—');
  assert.equal(formatQuotePrice(Number.NaN, 2), '—');
  assert.equal(formatQuotePrice(18000.15, 2), '18,000.15');
  assert.equal(formatAge(null), '—');
  assert.equal(formatAge(5), '5s ago');
  assert.equal(formatAge(125), '2m ago');
  assert.equal(formatAge(7200), '2h ago');
});

// --------------------------------------------------
// SESSION DATES (America/New_York)
// --------------------------------------------------

test('RTH default date: today after the open, previous weekday otherwise', () => {
  assert.equal(defaultSessionDate('new_york_rth', Date.parse('2026-03-04T15:00:00Z')), '2026-03-04'); // Wed 10:00 EST
  assert.equal(defaultSessionDate('new_york_rth', Date.parse('2026-03-04T14:00:00Z')), '2026-03-03'); // 09:00 EST
  assert.equal(defaultSessionDate('new_york_rth', Date.parse('2026-03-07T15:00:00Z')), '2026-03-06'); // Saturday
  assert.equal(defaultSessionDate('new_york_rth', Date.parse('2026-03-09T13:30:00Z')), '2026-03-09'); // Mon 09:30 EDT
  assert.equal(defaultSessionDate('new_york_rth', Date.parse('2026-03-09T05:00:00Z')), '2026-03-06'); // Mon 01:00 EDT
});

test('analytical day default date follows the 18:00 New York roll', () => {
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-04T22:59:00Z')), '2026-03-04'); // 17:59 EST
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-04T23:00:00Z')), '2026-03-05'); // 18:00 EST
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-06T23:30:00Z')), '2026-03-06'); // Fri 18:30
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-07T12:00:00Z')), '2026-03-06'); // Saturday
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-08T21:00:00Z')), '2026-03-06'); // Sun 17:00 EDT
  assert.equal(defaultSessionDate('analytical_day', Date.parse('2026-03-08T22:00:00Z')), '2026-03-09'); // Sun 18:00 EDT
});

// --------------------------------------------------
// CLIENT
// --------------------------------------------------

function stubFetch(status: number, body: unknown): typeof fetch {
  return (async () => new Response(body === undefined ? 'not json' : JSON.stringify(body), { status })) as typeof fetch;
}

test('apiFetch returns parsed JSON and builds the URL from runtime config', async () => {
  const before = getRuntimeApiConfig();
  setRuntimeApiConfig({ baseUrl: 'http://example.test:8000/' });
  let seenUrl = '';
  const fetchImpl = (async (url: string | URL | Request) => {
    seenUrl = String(url);
    return new Response(JSON.stringify({ ok: 1 }), { status: 200 });
  }) as typeof fetch;

  try {
    assert.deepEqual(await apiFetch('/health', { fetchImpl }), { ok: 1 });
    assert.equal(seenUrl, 'http://example.test:8000/health');
  } finally {
    setRuntimeApiConfig(before);
  }
});

test('apiFetch surfaces FastAPI detail messages', async () => {
  await assert.rejects(
    apiFetch('/x', { fetchImpl: stubFetch(422, { detail: 'Unsupported broker symbol: NQ.' }) }),
    (err: unknown) => err instanceof ApiError && err.status === 422 && err.message.includes('NQ'),
  );
  await assert.rejects(
    apiFetch('/x', { fetchImpl: stubFetch(422, { detail: [{ msg: 'Input should be a valid date' }] }) }),
    /valid date/,
  );
});

test('apiFetch reports unreachable backend and invalid JSON', async () => {
  const failing = (async () => { throw new TypeError('Failed to fetch'); }) as typeof fetch;
  await assert.rejects(apiFetch('/x', { fetchImpl: failing }), (err: unknown) =>
    err instanceof ApiError && err.status === 0 && /Cannot reach/.test(err.message));
  await assert.rejects(apiFetch('/x', { fetchImpl: stubFetch(200, undefined) }), /invalid response/);
});

test('apiFetch times out', async () => {
  const hanging = ((_url: unknown, init?: RequestInit) => new Promise<Response>((_, reject) => {
    init?.signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
  })) as typeof fetch;

  await assert.rejects(apiFetch('/x', { fetchImpl: hanging, config: { timeoutMs: 10 } }), /timed out/);
});

// --------------------------------------------------
// RESOURCE STORE
// --------------------------------------------------

function fakeScheduler() {
  let hidden = false;
  const timers: { fn: () => void; ms: number; id: number }[] = [];
  let next = 1;
  const scheduler: Scheduler = {
    setTimeout: (fn, ms) => {
      const id = next++;
      timers.push({ fn, ms, id });
      return id as unknown as ReturnType<typeof setTimeout>;
    },
    clearTimeout: (id) => {
      const i = timers.findIndex((t) => t.id === (id as unknown as number));
      if (i >= 0) timers.splice(i, 1);
    },
    isHidden: () => hidden,
    now: () => 1000,
  };
  return {
    scheduler,
    timers,
    setHidden: (value: boolean) => { hidden = value; },
    fire: () => { const t = timers.shift(); t?.fn(); },
  };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

test('store shares one request between subscribers', async () => {
  const fake = fakeScheduler();
  const store = createResourceStore(fake.scheduler);
  let calls = 0;
  const fetcher = async () => { calls += 1; return calls; };

  const unsubA = store.subscribe('k', fetcher, 5000, () => undefined);
  const unsubB = store.subscribe('k', fetcher, 5000, () => undefined);
  await flush();

  assert.equal(calls, 1);
  assert.equal(store.getState<number>('k').data, 1);
  assert.equal(fake.timers.length, 1);
  assert.equal(fake.timers[0].ms, 5000);
  unsubA();
  unsubB();
  assert.equal(fake.timers.length, 0); // polling stops with no subscribers
});

test('store keeps last good data and reports errors', async () => {
  const fake = fakeScheduler();
  const store = createResourceStore(fake.scheduler);
  let fail = false;
  const fetcher = async () => { if (fail) throw new Error('backend down'); return 'ok'; };

  store.subscribe('k', fetcher, 5000, () => undefined);
  await flush();
  fail = true;
  fake.fire();
  await flush();

  const state = store.getState<string>('k');
  assert.equal(state.data, 'ok');
  assert.equal(state.error, 'backend down');
  assert.equal(state.loading, false);
});

test('store does not fetch while the tab is hidden', async () => {
  const fake = fakeScheduler();
  const store = createResourceStore(fake.scheduler);
  let calls = 0;

  store.subscribe('k', async () => { calls += 1; return calls; }, 5000, () => undefined);
  await flush();
  fake.setHidden(true);
  fake.fire();
  await flush();

  assert.equal(calls, 1);
  assert.equal(fake.timers.length, 1); // rescheduled, not fetched
});

test('interval 0 fetches once without polling', async () => {
  const fake = fakeScheduler();
  const store = createResourceStore(fake.scheduler);

  store.subscribe('catalog', async () => 'x', 0, () => undefined);
  await flush();

  assert.equal(fake.timers.length, 0);
});

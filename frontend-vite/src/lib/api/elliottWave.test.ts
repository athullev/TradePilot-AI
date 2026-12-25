import test from 'node:test';
import assert from 'node:assert/strict';

import {
  EW_ENDPOINTS,
  decisionCounts,
  directionText,
  fmtLevel,
  fmtPct,
  freshness,
  freshnessText,
  alertIsActionable,
  alertStateText,
  priorityText,
  horizonText,
  profileLabel,
  scaleY,
  stateGroup,
  stateText,
  zoneText,
} from './elliottWave';

test('elliott endpoints are versioned, encoded and read-only by default', () => {
  assert.equal(EW_ENDPOINTS.status, '/api/v1/elliott-wave/status');
  assert.equal(EW_ENDPOINTS.analysis('EUR/USD', 'H1'), '/api/v1/elliott-wave/analysis/EUR%2FUSD/H1');
  assert.equal(
    EW_ENDPOINTS.results({ timeframe: 'H4', profile: 'MODERN_PROFILE', search: '', limit: 50 }),
    '/api/v1/elliott-wave/scanner/results?timeframe=H4&profile=MODERN_PROFILE&limit=50',
  );
  assert.equal(EW_ENDPOINTS.mtf('US30', 'CLASSIC_PROFILE'), '/api/v1/elliott-wave/mtf/US30?profile=CLASSIC_PROFILE');
  assert.equal(EW_ENDPOINTS.alerts({ unread_only: true }), '/api/v1/elliott-wave/alerts?unread_only=true');
  const all = JSON.stringify(EW_ENDPOINTS) + EW_ENDPOINTS.alertAction('snooze');
  assert.ok(!/order|trade|execute|position/i.test(all), 'no execution route is exposed');
});

test('formatters never invent values', () => {
  assert.equal(fmtPct(null), '—');
  assert.equal(fmtPct(12.345), '12.3%');
  assert.equal(fmtLevel(undefined), '—');
  assert.equal(fmtLevel('142.36', 2), '142.36');
  assert.equal(fmtLevel('abc'), '—');
  assert.equal(zoneText(null), '—');
  assert.equal(zoneText(['1.1', '1.2']), '1.1 – 1.2');
  assert.equal(horizonText({ bars_min: null, bars_max: null }), 'No horizon');
  assert.equal(horizonText({ bars_min: 3, bars_max: 12 }), '3–12 bars');
});

test('direction and state are expressed as text, not colour only', () => {
  assert.equal(directionText('BULLISH'), '▲ Bullish');
  assert.equal(directionText('DOWN'), '▼ Bearish');
  assert.equal(directionText(null), '— None');
  assert.equal(stateText('INSUFFICIENT_HISTORY'), 'Insufficient history');
  assert.equal(stateText(null), 'Not scanned');
  assert.equal(stateGroup('ANALYSED'), 'ok');
  assert.equal(stateGroup('ERROR'), 'bad');
  assert.equal(stateGroup('EXCLUDED'), 'off');
  assert.equal(profileLabel('MODERN_PROFILE'), 'Modern');
});

test('freshness treats missing data as unknown, never fresh', () => {
  assert.equal(freshness({ stale: null, stream_state: 'ANALYSED' }), 'unknown');
  // Phase 6: a bare stale=false is not proof of fresh data (a closed market has it too).
  assert.equal(freshness({ stale: false, stream_state: 'ANALYSED' }), 'unknown');
  assert.equal(freshness({ stale: true, stream_state: 'ANALYSED' }), 'stale');
  assert.equal(freshness({ stale: false, stream_state: 'INSUFFICIENT_HISTORY' }), 'unknown');
});

test('freshness follows the backend state and never shows closed or unverified data as live', () => {
  const row = (f: string, stale: boolean | null = false) => ({ stale, stream_state: 'ANALYSED', freshness: f });
  assert.equal(freshness(row('LIVE')), 'live');
  assert.equal(freshness(row('FRESH')), 'fresh');
  assert.equal(freshness(row('DELAYED')), 'delayed');
  assert.equal(freshness(row('STALE', true)), 'stale');
  assert.equal(freshness(row('MARKET_CLOSED')), 'closed');
  assert.equal(freshness(row('UNKNOWN_OFFSET', null)), 'unknown');
  assert.equal(freshness(row('NO_QUOTE', null)), 'unknown');
  assert.equal(freshness({ ...row('LIVE'), stream_state: 'QUARANTINED' }), 'unknown');
  assert.match(freshnessText(row('UNKNOWN_OFFSET', null)), /offset not set/);
  assert.match(freshnessText(row('MARKET_CLOSED')), /closed/i);
  for (const f of ['MARKET_CLOSED', 'STALE', 'DELAYED', 'UNKNOWN_OFFSET', 'NO_QUOTE']) {
    assert.doesNotMatch(freshnessText(row(f, f === 'STALE')), /live/i);
  }
});

test('decision counts and chart scaling', () => {
  const c = decisionCounts([
    { rule_id: 'ORIGIN2', evidence_class: 'H', decision: 'PASS', reason: '' },
    { rule_id: 'NS3', evidence_class: 'H', decision: 'PENDING', reason: '' },
    { rule_id: 'C14', evidence_class: 'D', decision: 'DISPUTED', reason: '' },
  ]);
  assert.deepEqual(c, { PASS: 1, FAIL: 0, PENDING: 1, DISPUTED: 1, NOT_APPLICABLE: 0 });
  assert.equal(scaleY(100, 100, 200, 116), 108);
  assert.equal(scaleY(200, 100, 200, 116), 8);
  assert.ok(Number.isFinite(scaleY(5, 5, 5, 100)));
});

test('disputed interpretations are flagged and never presented as valid counts', async () => {
  const { disputedTags, isDisputedInterpretation } = await import('./elliottWave');
  const triangleY = {
    certainty: 'DISPUTED', unranked: true, disputed_alternatives: [],
    children: [{ status: 'VERIFIED', observed_legs: 3 }, null,
      { status: 'UNCERTAIN', observed_legs: 5, disputed: ['C13:TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE'] }],
  };
  assert.deepEqual(disputedTags(triangleY), ['C13:TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE']);
  assert.equal(isDisputedInterpretation(triangleY), true);
  const valid = { certainty: 'VERIFIED_TO_DEPTH', unranked: false, disputed_alternatives: [], children: [] };
  assert.equal(isDisputedInterpretation(valid), false);
  assert.equal(isDisputedInterpretation({ ...valid, disputed_alternatives: ['ROLE12:DISPUTED_OBSERVED_TERMINAL_VARIANT'] }), true);
});

test('alert states and priority are explained in text', () => {
  assert.match(alertStateText('BASELINE'), /not notified/);
  assert.match(alertStateText('SUPERSEDED'), /invalidated/);
  assert.match(alertStateText('EXPIRED'), /expired/i);
  assert.equal(priorityText(1), 'P1 urgent');
  assert.equal(priorityText(undefined), 'P? unclassified');
  for (const st of ['BASELINE', 'EXPIRED', 'SUPERSEDED', 'RESOLVED']) assert.equal(alertIsActionable(st), false);
  for (const st of ['NEW', 'READ', 'ACKNOWLEDGED', 'SNOOZED']) assert.equal(alertIsActionable(st), true);
});

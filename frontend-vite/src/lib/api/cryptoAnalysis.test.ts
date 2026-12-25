import test from 'node:test';
import assert from 'node:assert/strict';

import {
  CRYPTO_ENDPOINTS,
  CRYPTO_TIMEFRAMES,
  analysisGroup,
  analysisText,
  conflictText,
  countText,
  fmtScore,
  fmtTime,
  invalidationText,
  positionText,
} from './cryptoAnalysis';

test('crypto analysis endpoints are versioned, encoded, keyed by instrument ID and read-only', () => {
  assert.equal(CRYPTO_ENDPOINTS.overview('CLASSIC_PROFILE'), '/api/v1/crypto/analysis/overview?profile=CLASSIC_PROFILE&reference_timeframe=H1');
  assert.equal(
    CRYPTO_ENDPOINTS.scanner({ timeframe: 'H4', search: '', profile: 'MODERN_PROFILE', actionable: true, limit: 50 }),
    '/api/v1/crypto/analysis/scanner?timeframe=H4&profile=MODERN_PROFILE&actionable=true&limit=50',
  );
  assert.equal(CRYPTO_ENDPOINTS.snapshot('CRY-ab/cd', 'H1'), '/api/v1/crypto/analysis/CRY-ab%2Fcd/H1/snapshot');
  assert.equal(CRYPTO_ENDPOINTS.candles('CRY-1', 'M5', 10), '/api/v1/crypto/data/CRY-1/candles?timeframe=M5&limit=10');
  const all = JSON.stringify(Object.values(CRYPTO_ENDPOINTS).map((f) => (f as (...a: string[]) => string)('CRY-1', 'H1')));
  assert.ok(!/order|trade|execute|position|run|collect/i.test(all), 'no execution or trigger route is exposed');
  assert.deepEqual([...CRYPTO_TIMEFRAMES], ['D1', 'H4', 'H1', 'M30', 'M15', 'M5', 'M1']);
});

test('analysis statuses map to honest groups and labels', () => {
  assert.equal(analysisGroup('ANALYSED'), 'ok');
  assert.equal(analysisGroup('UNCHANGED', true), 'ok');
  assert.equal(analysisGroup('UNCHANGED', false), 'wait');
  assert.equal(analysisGroup('ANALYSED_NOT_ACTIONABLE'), 'wait');
  assert.equal(analysisGroup('INSUFFICIENT_DATA'), 'wait');
  assert.equal(analysisGroup('QUALITY_REJECTED'), 'bad');
  assert.equal(analysisGroup(null), 'off');
  assert.equal(analysisText('QUALITY_REJECTED'), 'Quality rejected');
  assert.equal(analysisText(undefined), 'Not analysed');
});

test('formatters never invent values', () => {
  assert.equal(countText(null), '—');
  assert.equal(countText({ template: 'C01', name: 'Impulse', family: 'IMPULSE', id: 'x' }), 'C01 Impulse');
  assert.equal(positionText(null), '—');
  assert.equal(positionText({ stage: 3, expected_legs: 5, last_label: '3', lifecycle: 'DEVELOPING' }), '3/5 · wave 3');
  assert.equal(invalidationText(null), '—');
  assert.equal(invalidationText({ rule_id: 'CLEAR4', level: 93858.88, side: 'below' }, 2), 'below 93858.88 (CLEAR4)');
  assert.equal(fmtScore(null), '—');
  assert.equal(fmtTime(null), '—');
  assert.equal(fmtTime(0), '1970-01-01 00:00 UTC');
});

test('multi-timeframe conflicts are reported, never reconciled', () => {
  const frame = (direction: string | null) => ({ timeframe: 'H1', status: 'ANALYSED', actionable: true, direction, structure: null, count: null, position: null, candle_time: 1, knowledge_time: 1 });
  assert.equal(conflictText({ frames: [frame(null)], conflicts: [], aligned: false }), 'No directional context yet');
  assert.equal(conflictText({ frames: [frame('BULLISH')], conflicts: [], aligned: true }), 'All analysed timeframes agree');
  assert.match(conflictText({ frames: [frame('BULLISH'), frame('BEARISH')], aligned: false,
    conflicts: [{ higher: 'D1', lower: 'H1', higher_direction: 'BULLISH', lower_direction: 'BEARISH' }] }), /1 timeframe conflict \(reported/);
});

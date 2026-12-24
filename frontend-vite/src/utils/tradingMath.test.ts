import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateDailyLossUtilization,
  calculatePositionSize,
  calculateUnrealizedPnl,
  formatCurrency,
  validatePaperOrder,
} from './tradingMath';

test('calculatePositionSize computes accurate MNQ and MYM sizing', () => {
  const mnq = calculatePositionSize({
    accountBalance: 100000,
    riskPct: 1,
    stopLossPoints: 25,
    contractId: 'MNQ',
  });
  assert.equal(mnq.dollarRiskBudget, 1000);
  assert.equal(mnq.riskPerContract, 50); // 25 * $2
  assert.equal(mnq.recommendedContracts, 20);
  assert.equal(mnq.actualDollarRisk, 1000);

  const ym = calculatePositionSize({
    accountBalance: 100000,
    riskPct: 0.5,
    stopLossPoints: 40,
    contractId: 'YM',
  });
  assert.equal(ym.dollarRiskBudget, 500);
  assert.equal(ym.riskPerContract, 200); // 40 * $5
  assert.equal(ym.recommendedContracts, 2);
  assert.equal(ym.actualDollarRisk, 400);
});

test('calculateUnrealizedPnl handles long and short positions', () => {
  const longPnl = calculateUnrealizedPnl({
    id: '1',
    symbol: 'MNQ',
    side: 'LONG',
    contracts: 4,
    orderType: 'Market',
    entryPrice: 21400,
    markPrice: 21425,
    stopLoss: null,
    takeProfit: null,
    openedAt: '10:00',
  });
  assert.equal(longPnl, 200); // 25 pts * $2 * 4

  const shortPnl = calculateUnrealizedPnl({
    id: '2',
    symbol: 'MYM',
    side: 'SHORT',
    contracts: 2,
    orderType: 'Limit',
    entryPrice: 43900,
    markPrice: 43850,
    stopLoss: null,
    takeProfit: null,
    openedAt: '10:05',
  });
  assert.equal(shortPnl, 50); // 50 pts * $0.5 * 2
});

test('calculateDailyLossUtilization caps at 100% and handles profit days', () => {
  const profit = calculateDailyLossUtilization(100000, 2, 1200);
  assert.equal(profit.limitDollars, 2000);
  assert.equal(profit.usedDollars, 0);
  assert.equal(profit.utilizationPct, 0);

  const drawdown = calculateDailyLossUtilization(100000, 2, -2500);
  assert.equal(drawdown.usedDollars, 2500);
  assert.equal(drawdown.utilizationPct, 100);
  assert.equal(drawdown.remainingDollars, 0);
});

test('validatePaperOrder enforces directional stop and target logic', () => {
  assert.ok(
    validatePaperOrder({
      symbol: 'MNQ',
      side: 'LONG',
      orderType: 'Limit',
      contracts: 2,
      entryPrice: 21400,
      stopLoss: 21420,
      takeProfit: 21500,
    })?.includes('below entry'),
  );
  assert.equal(
    validatePaperOrder({
      symbol: 'MNQ',
      side: 'LONG',
      orderType: 'Limit',
      contracts: 2,
      entryPrice: 21400,
      stopLoss: 21360,
      takeProfit: 21480,
    }),
    null,
  );
});

test('formatCurrency formats signed and negative values cleanly', () => {
  assert.equal(formatCurrency(14820.5, true), '+$14,820.50');
  assert.equal(formatCurrency(-720, true), '-$720.00');
  assert.equal(formatCurrency(0, false, 0), '$0');
});

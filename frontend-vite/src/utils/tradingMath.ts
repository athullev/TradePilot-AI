import { CONTRACT_SPECS } from '../lib/api/mockData';
import type { ContractSpecId, PaperPosition } from '../types/trading';

export interface PositionSizeResult {
  dollarRiskBudget: number;
  riskPerContract: number;
  recommendedContracts: number;
  actualDollarRisk: number;
  notionalExposure: number;
}

/**
 * Pure position-sizing calculator for NASDAQ (NQ/MNQ) and US30 (YM/MYM) futures.
 */
export function calculatePositionSize(params: {
  accountBalance: number;
  riskPct: number;
  stopLossPoints: number;
  contractId: ContractSpecId;
}): PositionSizeResult {
  const spec = CONTRACT_SPECS[params.contractId];
  const safeBalance = Math.max(0, params.accountBalance);
  const safeRiskPct = Math.max(0, Math.min(params.riskPct, 25));
  const safeStop = Math.max(0.25, params.stopLossPoints);

  const dollarRiskBudget = (safeBalance * safeRiskPct) / 100;
  const riskPerContract = safeStop * spec.pointValue;
  const recommendedContracts = Math.floor(dollarRiskBudget / riskPerContract);
  const actualDollarRisk = recommendedContracts * riskPerContract;
  const notionalExposure = recommendedContracts * spec.referencePrice * spec.pointValue;

  return {
    dollarRiskBudget: Number(dollarRiskBudget.toFixed(2)),
    riskPerContract: Number(riskPerContract.toFixed(2)),
    recommendedContracts,
    actualDollarRisk: Number(actualDollarRisk.toFixed(2)),
    notionalExposure: Number(notionalExposure.toFixed(2)),
  };
}

/**
 * Calculates unrealized P&L for an open simulated futures position.
 */
export function calculateUnrealizedPnl(position: PaperPosition): number {
  const spec = CONTRACT_SPECS[position.symbol];
  const diff =
    position.side === 'LONG'
      ? position.markPrice - position.entryPrice
      : position.entryPrice - position.markPrice;
  return Number((diff * spec.pointValue * position.contracts).toFixed(2));
}

/**
 * Calculates daily drawdown usage percentage relative to daily loss limit.
 */
export function calculateDailyLossUtilization(
  accountBalance: number,
  dailyLossLimitPct: number,
  currentDailyPnl: number,
): {
  limitDollars: number;
  usedDollars: number;
  utilizationPct: number;
  remainingDollars: number;
} {
  const limitDollars = Math.max(0, (accountBalance * dailyLossLimitPct) / 100);
  const usedDollars = currentDailyPnl < 0 ? Math.abs(currentDailyPnl) : 0;
  const utilizationPct =
    limitDollars > 0 ? Math.min(100, Number(((usedDollars / limitDollars) * 100).toFixed(1))) : 0;
  const remainingDollars = Math.max(0, limitDollars - usedDollars);

  return {
    limitDollars: Number(limitDollars.toFixed(2)),
    usedDollars: Number(usedDollars.toFixed(2)),
    utilizationPct,
    remainingDollars: Number(remainingDollars.toFixed(2)),
  };
}

/**
 * Validates a simulated paper order before inserting into local session state.
 */
export function validatePaperOrder(input: {
  symbol: ContractSpecId;
  side: 'LONG' | 'SHORT';
  orderType: 'Market' | 'Limit';
  contracts: number;
  entryPrice: number;
  stopLoss: number | null;
  takeProfit: number | null;
}): string | null {
  if (!Number.isFinite(input.contracts) || input.contracts < 1 || input.contracts > 50) {
    return 'Contracts must be between 1 and 50 for simulated paper orders.';
  }
  if (!Number.isFinite(input.entryPrice) || input.entryPrice <= 0) {
    return 'Enter a valid positive price.';
  }
  if (input.stopLoss !== null) {
    if (input.stopLoss <= 0) return 'Stop loss must be greater than zero.';
    if (input.side === 'LONG' && input.stopLoss >= input.entryPrice) {
      return 'For a LONG order, stop loss must be below entry price.';
    }
    if (input.side === 'SHORT' && input.stopLoss <= input.entryPrice) {
      return 'For a SHORT order, stop loss must be above entry price.';
    }
  }
  if (input.takeProfit !== null) {
    if (input.takeProfit <= 0) return 'Take profit must be greater than zero.';
    if (input.side === 'LONG' && input.takeProfit <= input.entryPrice) {
      return 'For a LONG order, take profit must be above entry price.';
    }
    if (input.side === 'SHORT' && input.takeProfit >= input.entryPrice) {
      return 'For a SHORT order, take profit must be below entry price.';
    }
  }
  return null;
}

export function formatCurrency(value: number, withSign = false, decimals = 2): string {
  const absFormatted = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (value < 0) return `-$${absFormatted}`;
  if (withSign && value > 0) return `+$${absFormatted}`;
  return `$${absFormatted}`;
}

export function formatPrice(value: number, decimals = 2): string {
  return value.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatR(value: number): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}R`;
}

export function formatSignedNumber(value: number, decimals = 0): string {
  const formatted = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (value < 0) return `-${formatted}`;
  if (value > 0) return `+${formatted}`;
  return formatted;
}

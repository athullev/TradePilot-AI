import type { DataMode } from '../lib/api/config';

export type NavPageId =
  | 'overview'
  | 'market-watch'
  | 'charts'
  | 'strategies'
  | 'order-flow'
  | 'elliott-wave'
  | 'crypto-analysis'
  | 'alerts'
  | 'trade-monitor'
  | 'analytics'
  | 'risk'
  | 'paper-trading'
  | 'settings';

export type TimeframeKey = '1D' | '7D' | '30D' | '3M' | 'YTD';

export type ChartTimeframe = '1m' | '5m' | '15m' | '1H' | '4H';

export type IndexSymbol = 'NAS100' | 'US30';

export type ContractSpecId = 'NQ' | 'MNQ' | 'YM' | 'MYM';

export interface ContractSpec {
  id: ContractSpecId;
  symbol: string;
  index: IndexSymbol;
  name: string;
  pointValue: number;
  tickSize: number;
  tickValue: number;
  referencePrice: number;
}

export interface MarketQuote {
  symbol: string;
  displayName: string;
  category: 'Core Index' | 'Micro Futures' | 'Cross-Asset';
  lastPrice: number;
  changePts: number;
  changePct: number;
  bid: number;
  ask: number;
  spread: number;
  sessionHigh: number;
  sessionLow: number;
  vwap: number;
  sessionDelta: number;
  volume: number;
  bias: 'Bullish' | 'Neutral' | 'Bearish';
  sparkline: number[];
  decimals: number;
}

export interface EquityPoint {
  label: string;
  pnl: number;
  cumulativeR: number;
  balance: number;
  benchmarkPct: number;
  drawdownPct: number;
}

export interface OverviewMetrics {
  timeframe: TimeframeKey;
  netPnl: number;
  netPnlPct: number;
  winRate: number;
  winRateDelta: number;
  profitFactor: number;
  avgR: number;
  totalTrades: number;
  tradesPerDay: number;
  expectancyR: number;
  winningCount: number;
  losingCount: number;
  avgWin: number;
  avgLoss: number;
  longWinRate: number;
  shortWinRate: number;
  bestSession: string;
  bestSessionEdge: string;
  topStrategyName: string;
  topStrategyR: number;
  maxDrawdownPct: number;
  equityCurve: EquityPoint[];
  edgeInsight: {
    headline: string;
    body: string;
    highlightMetric: string;
    targetPage: NavPageId;
  };
}

export interface ConsistencyDay {
  dayNumber: number;
  label: string;
  isWeekend: boolean;
  isToday?: boolean;
  realizedR: number | null;
  trades: number;
  primarySymbol: string;
  note: string;
}

export interface ExecutionRecord {
  id: string;
  side: 'BUY' | 'SELL';
  symbol: string;
  strategy: string;
  timestamp: string;
  entryPrice: number;
  exitPrice: number;
  realizedR: number;
  netPnl: number;
  positionSize: string;
  duration: string;
  commission: number;
  setupGrade: 'A+ Setup' | 'A Setup' | 'B Setup';
  notes: string;
}

export interface OhlcCandle {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  delta: number;
  ema20: number;
  vwap: number;
}

export interface StrategyItem {
  id: string;
  name: string;
  market: 'NAS100' | 'US30' | 'NAS100 / US30';
  sessionWindow: string;
  status: 'Active' | 'Paused' | 'Testing';
  winRate: number;
  profitFactor: number;
  expectancyR: number;
  totalTrades: number;
  netR: number;
  maxDrawdownPct: number;
  avgHoldTime: string;
  rules: string[];
  monthlySeries: { month: string; rMultiple: number }[];
}

export interface FootprintLevel {
  price: number;
  bidVol: number;
  askVol: number;
  delta: number;
  imbalance: 'buy' | 'sell' | 'none';
  isPoc?: boolean;
  isValueArea?: boolean;
}

export interface OrderFlowTapeEvent {
  id: string;
  time: string;
  symbol: IndexSymbol;
  eventType: 'Absorption' | 'Aggressive Sweep' | 'Delta Divergence' | 'Block Print' | 'Iceberg Bid';
  price: number;
  size: number;
  side: 'Bullish' | 'Bearish';
  note: string;
}

export interface TradingAlert {
  id: string;
  symbol: IndexSymbol;
  conditionType: 'Price Above' | 'Price Below' | 'CVD Threshold' | 'Session High Break' | 'Delta Divergence';
  threshold: number;
  note: string;
  active: boolean;
  triggeredAt?: string;
  createdAt: string;
  channel: 'In-App' | 'Webhook' | 'Desktop';
}

export interface PaperPosition {
  id: string;
  symbol: ContractSpecId;
  side: 'LONG' | 'SHORT';
  contracts: number;
  orderType: 'Market' | 'Limit';
  entryPrice: number;
  markPrice: number;
  stopLoss: number | null;
  takeProfit: number | null;
  openedAt: string;
}

export interface PaperOrderHistoryItem {
  id: string;
  symbol: ContractSpecId;
  side: 'LONG' | 'SHORT';
  contracts: number;
  entryPrice: number;
  exitPrice: number;
  realizedPnl: number;
  closedAt: string;
  reason: string;
}

export interface RiskConfig {
  accountBalance: number;
  dailyLossLimitPct: number;
  maxRiskPerTradePct: number;
  maxOpenContracts: number;
  maxDailyTrades: number;
  currentDailyPnl: number;
  tradesTakenToday: number;
}

export interface TerminalSettings {
  apiBaseUrl: string;
  dataMode: DataMode;
  defaultSymbol: IndexSymbol;
  defaultTimeframe: ChartTimeframe;
  defaultRiskPct: number;
  accountLabel: string;
  timezone: 'UTC' | 'EST' | 'GMT';
  compactRows: boolean;
}

import { apiFetch } from './client';
import { DEFAULT_API_CONFIG, FASTAPI_ENDPOINTS } from './config';
import {
  MOCK_ALERTS,
  MOCK_CONSISTENCY_DAYS,
  MOCK_FOOTPRINT_BY_SYMBOL,
  MOCK_MARKET_QUOTES,
  MOCK_ORDER_FLOW_TAPE,
  MOCK_OVERVIEW_BY_TIMEFRAME,
  MOCK_RECENT_EXECUTIONS,
  MOCK_RISK_CONFIG,
  MOCK_STRATEGIES,
  generateMockCandles,
} from './mockData';
import type {
  ChartTimeframe,
  ConsistencyDay,
  ExecutionRecord,
  FootprintLevel,
  IndexSymbol,
  MarketQuote,
  OhlcCandle,
  OrderFlowTapeEvent,
  OverviewMetrics,
  RiskConfig,
  StrategyItem,
  TimeframeKey,
  TradingAlert,
} from '../../types/trading';

export interface OverviewPayload {
  metrics: OverviewMetrics;
  consistency: ConsistencyDay[];
  recentExecutions: ExecutionRecord[];
  quotes: MarketQuote[];
  dataSource: 'mock' | 'fastapi';
}

export interface OrderFlowPayload {
  footprint: FootprintLevel[];
  tape: OrderFlowTapeEvent[];
  cumulativeDelta: { time: string; delta: number; price: number }[];
  dataSource: 'mock' | 'fastapi';
}

function isFastApiMode(mode?: 'mock' | 'fastapi') {
  return (mode ?? DEFAULT_API_CONFIG.dataMode) === 'fastapi';
}

/**
 * Clean service boundary between React UI components and the future FastAPI backend.
 * Currently returns deterministic mock fixtures; no real network calls are issued in mock mode.
 */
export const tradingService = {
  async getOverview(timeframe: TimeframeKey, mode?: 'mock' | 'fastapi'): Promise<OverviewPayload> {
    if (isFastApiMode(mode)) {
      return apiFetch<OverviewPayload>(FASTAPI_ENDPOINTS.overview(timeframe));
    }
    return {
      metrics: MOCK_OVERVIEW_BY_TIMEFRAME[timeframe],
      consistency: MOCK_CONSISTENCY_DAYS,
      recentExecutions: MOCK_RECENT_EXECUTIONS,
      quotes: MOCK_MARKET_QUOTES,
      dataSource: 'mock',
    };
  },

  async getQuotes(mode?: 'mock' | 'fastapi'): Promise<MarketQuote[]> {
    if (isFastApiMode(mode)) {
      return apiFetch<MarketQuote[]>(FASTAPI_ENDPOINTS.quotes);
    }
    return MOCK_MARKET_QUOTES;
  },

  async getCandles(
    symbol: IndexSymbol,
    timeframe: ChartTimeframe,
    mode?: 'mock' | 'fastapi',
  ): Promise<OhlcCandle[]> {
    if (isFastApiMode(mode)) {
      return apiFetch<OhlcCandle[]>(FASTAPI_ENDPOINTS.candles(symbol, timeframe));
    }
    return generateMockCandles(symbol, timeframe);
  },

  async getStrategies(mode?: 'mock' | 'fastapi'): Promise<StrategyItem[]> {
    if (isFastApiMode(mode)) {
      return apiFetch<StrategyItem[]>(FASTAPI_ENDPOINTS.strategies);
    }
    return MOCK_STRATEGIES;
  },

  async getOrderFlow(symbol: IndexSymbol, mode?: 'mock' | 'fastapi'): Promise<OrderFlowPayload> {
    if (isFastApiMode(mode)) {
      return apiFetch<OrderFlowPayload>(FASTAPI_ENDPOINTS.orderFlow(symbol));
    }
    const base = symbol === 'NAS100' ? 21310 : 43955;
    const step = symbol === 'NAS100' ? 14 : -9;
    const deltas = symbol === 'NAS100'
      ? [-420, -180, 620, 1240, 1890, 1520, 2680, 3410, 4120, 4820]
      : [180, 90, -240, -610, -480, -820, -950, -1080, -1160, -1240];
    const times = ['09:30', '09:45', '10:00', '10:15', '10:30', '10:45', '11:00', '11:30', '12:00', '12:30'];

    return {
      footprint: MOCK_FOOTPRINT_BY_SYMBOL[symbol],
      tape: MOCK_ORDER_FLOW_TAPE,
      cumulativeDelta: times.map((time, i) => ({
        time,
        delta: deltas[i],
        price: Number((base + i * step + (i % 2 === 0 ? 4 : -3)).toFixed(symbol === 'NAS100' ? 1 : 0)),
      })),
      dataSource: 'mock',
    };
  },

  async getAlerts(mode?: 'mock' | 'fastapi'): Promise<TradingAlert[]> {
    if (isFastApiMode(mode)) {
      return apiFetch<TradingAlert[]>(FASTAPI_ENDPOINTS.alerts);
    }
    return MOCK_ALERTS;
  },

  async getRiskConfig(mode?: 'mock' | 'fastapi'): Promise<RiskConfig> {
    if (isFastApiMode(mode)) {
      return apiFetch<RiskConfig>(FASTAPI_ENDPOINTS.riskProfile);
    }
    return MOCK_RISK_CONFIG;
  },
};

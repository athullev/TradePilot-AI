import { apiFetch, type RequestOptions } from './client';
import { ENDPOINTS } from './config';
import type {
  AlertsResponse,
  HealthResponse,
  Mt5StatusResponse,
  OrderFlowSummaryResponse,
  QuoteBarsResponse,
  StrategyCatalogResponse,
  TpoResponse,
} from './backendTypes';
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
import { brokerSymbolFor, SYMBOL_MAP } from './symbols';
import type { ChartTimeframe, IndexSymbol, TimeframeKey } from '../../types/trading';

export type TpoSegment = 'new_york_rth' | 'analytical_day';

/**
 * Live FastAPI service. Every method calls a real, read-only endpoint
 * (see ENDPOINTS). Features without backend support are not here: the
 * UI shows them as unavailable instead of faking data.
 */
export const liveService = {
  getHealth(options?: RequestOptions) {
    return apiFetch<HealthResponse>(ENDPOINTS.health, options);
  },

  getMt5Status(options?: RequestOptions) {
    return apiFetch<Mt5StatusResponse>(ENDPOINTS.mt5Status, options);
  },

  getAlerts(limit = 100, options?: RequestOptions) {
    return apiFetch<AlertsResponse>(ENDPOINTS.alerts(limit), options);
  },

  getStrategyCatalog(options?: RequestOptions) {
    return apiFetch<StrategyCatalogResponse>(ENDPOINTS.strategyCatalog, options);
  },

  getQuoteBars(symbol: IndexSymbol, timeframe: ChartTimeframe, limit = 200, options?: RequestOptions) {
    return apiFetch<QuoteBarsResponse>(
      ENDPOINTS.quoteBars(brokerSymbolFor(symbol), timeframe, limit),
      options,
    );
  },

  getTpoProfile(symbol: IndexSymbol, segment: TpoSegment, sessionDate?: string, options?: RequestOptions) {
    return apiFetch<TpoResponse>(
      ENDPOINTS.tpo(brokerSymbolFor(symbol), segment, sessionDate),
      options,
    );
  },

  getOrderFlowSummary(symbol: IndexSymbol, options?: RequestOptions) {
    return apiFetch<OrderFlowSummaryResponse>(
      ENDPOINTS.orderFlowSummary(SYMBOL_MAP[symbol].canonicalSymbol),
      options,
    );
  },
};

/**
 * Simulated fixtures, used ONLY in explicitly labelled mock mode
 * (VITE_DATA_MODE=mock or the Settings page). Never shown as live data.
 */
export const mockService = {
  overview(timeframe: TimeframeKey) {
    return {
      metrics: MOCK_OVERVIEW_BY_TIMEFRAME[timeframe],
      consistency: MOCK_CONSISTENCY_DAYS,
      recentExecutions: MOCK_RECENT_EXECUTIONS,
      quotes: MOCK_MARKET_QUOTES,
    };
  },
  quotes: () => MOCK_MARKET_QUOTES,
  candles: (symbol: IndexSymbol, timeframe: ChartTimeframe) => generateMockCandles(symbol, timeframe),
  strategies: () => MOCK_STRATEGIES,
  footprint: (symbol: IndexSymbol) => MOCK_FOOTPRINT_BY_SYMBOL[symbol],
  tape: () => MOCK_ORDER_FLOW_TAPE,
  alerts: () => MOCK_ALERTS,
  riskConfig: () => MOCK_RISK_CONFIG,
};

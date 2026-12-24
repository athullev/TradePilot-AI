import { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  ArrowRight,
  CandlestickChart,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Lightbulb,
  Percent,
  Scale,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import {
  MOCK_CONSISTENCY_DAYS,
  MOCK_MARKET_QUOTES,
  MOCK_OVERVIEW_BY_TIMEFRAME,
  MOCK_RECENT_EXECUTIONS,
} from '../lib/api/mockData';
import type {
  ConsistencyDay,
  IndexSymbol,
  NavPageId,
  TimeframeKey,
} from '../types/trading';
import {
  formatCurrency,
  formatPrice,
  formatR,
  formatSignedNumber,
} from '../utils/tradingMath';
import {
  DataBadge,
  MiniSparkline,
  SectionHeader,
  SegmentedControl,
} from '../components/ui/Primitives';
import { AccountPanel } from '../components/platform/PlatformPanels';
import { LiveQuoteCards } from '../components/live/LiveQuoteBits';
import { getRuntimeApiConfig } from '../lib/api/config';
import { useLiveQuotes } from '../lib/api/useBackendData';

interface OverviewPageProps {
  onNavigate: (page: NavPageId) => void;
  onSelectChartSymbol: (symbol: IndexSymbol) => void;
}

type CurveMetric = 'pnl' | 'cumulativeR' | 'balance' | 'drawdownPct';

const TIMEFRAME_OPTIONS: { value: TimeframeKey; label: string }[] = [
  { value: '1D', label: '1D' },
  { value: '7D', label: '7D' },
  { value: '30D', label: '30D' },
  { value: '3M', label: '3M' },
  { value: 'YTD', label: 'YTD' },
];

const CURVE_OPTIONS: { value: CurveMetric; label: string }[] = [
  { value: 'pnl', label: 'Net P&L' },
  { value: 'cumulativeR', label: 'Cumulative R' },
  { value: 'balance', label: 'Account Balance' },
  { value: 'drawdownPct', label: 'Drawdown' },
];

function getConsistencyTileStyle(day: ConsistencyDay, isSelected: boolean): string {
  const ring = isSelected ? 'ring-1 ring-[#E2C27E]' : '';
  if (day.isWeekend) {
    return `bg-[#121210] border-[#1F1E1B] text-[#55524B] ${ring}`;
  }
  const r = day.realizedR ?? 0;
  if (r >= 2.2) {
    return `bg-[#183428] border-[#265441] text-[#69E3B5] ${ring}`;
  }
  if (r > 0) {
    return `bg-[#172820] border-[#223B30] text-[#4ADEA8] ${ring}`;
  }
  if (r < 0) {
    return `bg-[#301919] border-[#4A2626] text-[#F27979] ${ring}`;
  }
  return `bg-[#1B1A17] border-[#2A2823] text-[#8F8A80] ${ring}`;
}

export function OverviewPage({ onNavigate, onSelectChartSymbol }: OverviewPageProps) {
  const [timeframe, setTimeframe] = useState<TimeframeKey>('30D');
  const [curveMetric, setCurveMetric] = useState<CurveMetric>('pnl');
  const [selectedDay, setSelectedDay] = useState<ConsistencyDay>(
    MOCK_CONSISTENCY_DAYS[MOCK_CONSISTENCY_DAYS.length - 1],
  );
  const [expandedTradeId, setExpandedTradeId] = useState<string>('EX-4821');

  const mockMode = getRuntimeApiConfig().dataMode === 'mock';
  const live = useLiveQuotes();
  const data = MOCK_OVERVIEW_BY_TIMEFRAME[timeframe];
  const coreQuotes = MOCK_MARKET_QUOTES.filter((q) => q.category === 'Core Index');
  const totalCount = data.winningCount + data.losingCount;
  const winPctWidth = totalCount > 0 ? Math.round((data.winningCount / totalCount) * 100) : 50;
  const rrRatio = Math.abs(data.avgLoss) > 0 ? (data.avgWin / Math.abs(data.avgLoss)).toFixed(2) : '0.00';

  const formatYAxis = (v: number) => {
    if (curveMetric === 'cumulativeR') return `${v > 0 ? '+' : ''}${v.toFixed(0)}R`;
    if (curveMetric === 'drawdownPct') return `${v.toFixed(1)}%`;
    if (curveMetric === 'balance') return `$${(v / 1000).toFixed(0)}k`;
    return v === 0 ? '$0' : `${v > 0 ? '+' : '-'}$${(Math.abs(v) / 1000).toFixed(0)}k`;
  };

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <SectionHeader
        meta={mockMode ? 'Simulated Prototype · NASDAQ & US30 · NY Session' : 'Live MT5 quotes · Performance panels are sample data'}
        title="Good morning, Trader"
        subtitle={
          mockMode
            ? 'Here is how your simulated strategy and order flow performance are tracking.'
            : 'Live NAS100 (USTEC) and US30 CFD quotes from MT5. Account performance tracking is not connected yet, so the panels below show sample data.'
        }
        action={
          <SegmentedControl
            options={TIMEFRAME_OPTIONS}
            value={timeframe}
            onChange={setTimeframe}
            ariaLabel="Overview timeframe"
          />
        }
      />

      {!mockMode && <AccountPanel />}

      {!mockMode && (
        <LiveQuoteCards
          quotes={live.quotes}
          loading={live.loading}
          error={live.error}
          onRetry={live.refresh}
          onOpen={(symbol) => {
            onSelectChartSymbol(symbol);
            onNavigate('charts');
          }}
        />
      )}

      {!mockMode && (
        <div className="flex flex-col gap-2 rounded-xl border border-[#3A3630] bg-[#151412] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-[#B5B0A6]">
            <span className="font-semibold text-[#F1EFEA]">Sample data, not your account.</span>{' '}
            The performance figures, equity curve, consistency matrix and executions below are
            simulated examples. TradePilot has no trade-history backend yet and never places broker orders.
          </p>
          <DataBadge kind="simulated" label="Sample performance" />
        </div>
      )}

      {/* 6-Column KPI Strip */}
      <section aria-label="Key performance metrics" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Net P&amp;L</span>
            <TrendingUp className="h-3.5 w-3.5 text-[#4ADEA8]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#F1EFEA]">
              {formatCurrency(data.netPnl, true, data.netPnl % 1 === 0 ? 0 : 2)}
            </p>
            <p className="mt-1 text-xs font-mono tabular-nums text-[#847F75]">
              <span className="text-[#4ADEA8]">+{data.netPnlPct.toFixed(2)}%</span> vs start
            </p>
          </div>
        </div>

        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Win Rate</span>
            <CheckCircle2 className="h-3.5 w-3.5 text-[#C9A65C]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#F1EFEA]">
              {data.winRate.toFixed(1)}%
            </p>
            <p className="mt-1 text-xs font-mono tabular-nums text-[#847F75]">
              <span className="text-[#4ADEA8]">+{data.winRateDelta.toFixed(1)}%</span> delta
            </p>
          </div>
        </div>

        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Profit Factor</span>
            <Scale className="h-3.5 w-3.5 text-[#9A958B]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#E2C27E]">
              {data.profitFactor.toFixed(2)}
            </p>
            <p className="mt-1 text-xs text-[#847F75]">Target above 2.00</p>
          </div>
        </div>

        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Avg R-Multiple</span>
            <Percent className="h-3.5 w-3.5 text-[#9A958B]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#F1EFEA]">
              {formatR(data.avgR)}
            </p>
            <p className="mt-1 text-xs text-[#4ADEA8]">Positive skew</p>
          </div>
        </div>

        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Total Trades</span>
            <CandlestickChart className="h-3.5 w-3.5 text-[#9A958B]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#F1EFEA]">
              {data.totalTrades}
            </p>
            <p className="mt-1 text-xs text-[#847F75]">
              {data.tradesPerDay.toFixed(1)} trades per day
            </p>
          </div>
        </div>

        <div className="surface-panel rounded-xl p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between text-xs text-[#8F8A80]">
            <span>Max Drawdown</span>
            <ShieldCheck className="h-3.5 w-3.5 text-[#9A958B]" strokeWidth={1.75} />
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums text-[#F27979]">
              {data.maxDrawdownPct.toFixed(2)}%
            </p>
            <p className="mt-1 text-xs text-[#847F75]">Expectancy {formatR(data.expectancyR)}</p>
          </div>
        </div>
      </section>

      {/* Core Indices Snapshot (NASDAQ & US30): simulated, mock mode only */}
      {mockMode && (
      <section aria-label="Core index snapshot" className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {coreQuotes.map((q) => {
          const isPositive = q.changePts >= 0;
          const idxSym = q.symbol as IndexSymbol;
          return (
            <button
              key={q.symbol}
              type="button"
              onClick={() => {
                onSelectChartSymbol(idxSym);
                onNavigate('charts');
              }}
              className="surface-panel group rounded-xl p-4 text-left transition-colors duration-150 hover:border-[#3A362C] hover:bg-[#171714] cursor-pointer"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-xs text-[#8F8A80]">
                    <span className="font-semibold text-[#E2C27E]">{q.symbol}</span>
                    <span aria-hidden="true">·</span>
                    <span className="truncate">{q.displayName}</span>
                    <span aria-hidden="true" className="hidden sm:inline">·</span>
                    <span className={`hidden sm:inline ${isPositive ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>
                      {q.bias}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
                    <span className="font-mono text-2xl font-semibold tabular-nums text-[#F1EFEA]">
                      {formatPrice(q.lastPrice, q.decimals)}
                    </span>
                    <span
                      className={`font-mono text-xs font-medium tabular-nums whitespace-nowrap ${
                        isPositive ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                      }`}
                    >
                      {formatSignedNumber(q.changePts, q.decimals)} ({isPositive ? '+' : ''}
                      {q.changePct.toFixed(2)}%)
                    </span>
                  </div>
                </div>
                <div className="hidden sm:block shrink-0">
                  <MiniSparkline data={q.sparkline} positive={isPositive} />
                </div>
              </div>
              <div className="mt-3.5 grid grid-cols-3 gap-2 border-t border-[#22211E] pt-3 text-xs">
                <div>
                  <span className="text-[#78736A]">VWAP</span>
                  <p className="mt-0.5 font-mono tabular-nums text-[#D8D3C8]">
                    {formatPrice(q.vwap, q.decimals)}
                  </p>
                </div>
                <div>
                  <span className="text-[#78736A]">Delta</span>
                  <p
                    className={`mt-0.5 font-mono tabular-nums ${
                      q.sessionDelta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                    }`}
                  >
                    {formatSignedNumber(q.sessionDelta)}
                  </p>
                </div>
                <div className="text-right">
                  <span className="text-[#78736A]">
                    <span className="sm:hidden">Spread</span>
                    <span className="hidden sm:inline">Bid / Ask</span>
                  </span>
                  <p className="mt-0.5 font-mono tabular-nums text-[#D8D3C8] whitespace-nowrap">
                    <span className="sm:hidden">{formatPrice(q.spread, q.decimals)}</span>
                    <span className="hidden sm:inline">
                      {formatPrice(q.bid, q.decimals)} / {formatPrice(q.ask, q.decimals)}
                    </span>
                  </p>
                </div>
              </div>
            </button>
          );
        })}
      </section>
      )}

      {/* Primary Focal Anchor: Account Performance Curve */}
      <section aria-label="Account performance chart" className="surface-panel rounded-xl p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#F1EFEA]">Account Performance</h2>
            <p className="mt-0.5 text-xs text-[#8F8A80]">
              Cumulative simulated equity curve and benchmark alignment ({timeframe})
            </p>
          </div>
          <div className="overflow-x-auto">
            <SegmentedControl
              options={CURVE_OPTIONS}
              value={curveMetric}
              onChange={setCurveMetric}
              ariaLabel="Performance chart metric"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-5 text-xs text-[#9A958B]">
          <span className="flex items-center gap-2">
            <span className="inline-block h-0.5 w-4 bg-[#E2C27E]" aria-hidden="true" />
            <span>
              TradePilot Mock ({data.netPnlPct >= 0 ? '+' : ''}
              {data.netPnlPct.toFixed(1)}%)
            </span>
          </span>
          {curveMetric === 'pnl' && (
            <span className="flex items-center gap-2">
              <span
                className="inline-block h-0 w-4 border-t border-dashed border-[#6D6960]"
                aria-hidden="true"
              />
              <span>
                Benchmark Ref (+
                {data.equityCurve[data.equityCurve.length - 1]?.benchmarkPct.toFixed(1)}%)
              </span>
            </span>
          )}
        </div>

        <div className="mt-4 h-[290px] w-full" data-testid="overview-equity-chart">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.equityCurve} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id="tpGoldFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#E2C27E" stopOpacity={0.26} />
                  <stop offset="100%" stopColor="#E2C27E" stopOpacity={0.01} />
                </linearGradient>
                <linearGradient id="tpDrawdownFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#F27979" stopOpacity={0.24} />
                  <stop offset="100%" stopColor="#F27979" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#22211E" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                axisLine={false}
                tickLine={false}
                padding={{ left: 6, right: 12 }}
                tick={{ fill: '#7D786E', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                dy={8}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                tickFormatter={formatYAxis}
                tick={{ fill: '#7D786E', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                width={58}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#191815',
                  borderColor: '#343129',
                  borderRadius: '8px',
                  fontSize: '12px',
                  color: '#F1EFEA',
                  fontFamily: 'JetBrains Mono',
                }}
                labelStyle={{ color: '#C9A65C', marginBottom: '4px' }}
                formatter={(value: unknown, name: unknown) => {
                  const num = Number(value ?? 0);
                  if (name === 'pnl') return [formatCurrency(num, true), 'Mock Net P&L'];
                  if (name === 'cumulativeR') return [formatR(num), 'Cumulative R'];
                  if (name === 'balance') return [formatCurrency(num), 'Account Balance'];
                  if (name === 'drawdownPct') return [`${num.toFixed(2)}%`, 'Drawdown'];
                  return [`+${num.toFixed(2)}%`, 'Benchmark Ref'];
                }}
              />
              <Area
                type="monotone"
                dataKey={curveMetric}
                stroke={curveMetric === 'drawdownPct' ? '#F27979' : '#E2C27E'}
                strokeWidth={2.2}
                fill={curveMetric === 'drawdownPct' ? 'url(#tpDrawdownFill)' : 'url(#tpGoldFill)'}
                isAnimationActive={false}
                activeDot={{
                  r: 5,
                  fill: curveMetric === 'drawdownPct' ? '#F27979' : '#E2C27E',
                  stroke: '#11110F',
                  strokeWidth: 2,
                }}
              />
              {curveMetric === 'pnl' && (
                <Line
                  type="monotone"
                  dataKey={(pt) => Math.round(pt.benchmarkPct * 1000)}
                  stroke="#6D6960"
                  strokeWidth={1.4}
                  strokeDasharray="4 4"
                  dot={false}
                  isAnimationActive={false}
                  name="benchmarkPct"
                />
              )}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Edge Discovery Banner */}
      <section className="surface-panel rounded-xl px-5 py-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3.5 min-w-0">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#3B3424] bg-[#211D14] text-[#E2C27E]">
            <Lightbulb className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div className="min-w-0">
            <p className="text-xs font-semibold text-[#C9A65C]">{data.edgeInsight.headline}</p>
            <p className="mt-0.5 text-sm text-[#D8D3C8]">
              {data.edgeInsight.body}{' '}
              <span className="font-mono text-xs text-[#4ADEA8]">
                ({data.edgeInsight.highlightMetric})
              </span>
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onNavigate(data.edgeInsight.targetPage)}
          className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 self-start sm:self-center text-xs font-medium text-[#E2C27E] hover:text-[#F2DCA5] transition-colors cursor-pointer"
        >
          <span>Inspect Flow</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </section>

      {/* 2-Column Balanced Analytics Row */}
      <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* Execution Dynamics */}
        <div className="surface-panel rounded-xl p-5 flex flex-col justify-between gap-5">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-[#F1EFEA]">Execution Dynamics</h3>
              <span className="text-xs text-[#7D786E]">Edge distribution</span>
            </div>

            <div className="mt-5 space-y-5">
              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[#9A958B]">Winning vs Losing Trades</span>
                  <span className="font-mono tabular-nums text-[#F1EFEA]">
                    {data.winningCount}W / {data.losingCount}L ·{' '}
                    <span className="text-[#4ADEA8]">{data.winRate.toFixed(1)}%</span>
                  </span>
                </div>
                <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#2A1D1D]">
                  <div
                    className="h-full rounded-full bg-[#38B889]"
                    style={{ width: `${winPctWidth}%` }}
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[#9A958B]">Avg Win vs Avg Loss</span>
                  <span className="font-mono tabular-nums">
                    <span className="text-[#4ADEA8]">{formatCurrency(data.avgWin, true, 0)}</span>
                    <span className="text-[#66625A]"> / </span>
                    <span className="text-[#F27979]">{formatCurrency(data.avgLoss, true, 0)}</span>
                    <span className="ml-2 text-[#E2C27E]">{rrRatio} R:R</span>
                  </span>
                </div>
                <div className="mt-2 flex h-2 w-full gap-1 overflow-hidden rounded-full">
                  <div
                    className="h-full rounded-full bg-[#38B889]"
                    style={{
                      width: `${Math.round(
                        (data.avgWin / Math.max(data.avgWin + Math.abs(data.avgLoss), 1)) * 100,
                      )}%`,
                    }}
                  />
                  <div
                    className="h-full rounded-full bg-[#C95C5C]"
                    style={{
                      width: `${Math.round(
                        (Math.abs(data.avgLoss) / Math.max(data.avgWin + Math.abs(data.avgLoss), 1)) * 100,
                      )}%`,
                    }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 border-t border-[#22211E] pt-4 sm:grid-cols-2">
                <div>
                  <p className="text-xs text-[#847F75]">Long vs Short Win Rate</p>
                  <p className="mt-1 font-mono text-sm tabular-nums text-[#F1EFEA]">
                    Long <span className="text-[#4ADEA8]">{data.longWinRate}%</span>
                    <span className="mx-2 text-[#4F4C45]">|</span>
                    Short <span className="text-[#E2C27E]">{data.shortWinRate}%</span>
                  </p>
                  <p className="mt-0.5 text-xs text-[#78736A]">
                    {data.longWinRate >= data.shortWinRate ? 'Long' : 'Short'} directional skew
                  </p>
                </div>
                <div>
                  <p className="text-xs text-[#847F75]">Best Session Window</p>
                  <p className="mt-1 text-sm font-medium text-[#F1EFEA]">{data.bestSession}</p>
                  <p className="mt-0.5 font-mono text-xs text-[#4ADEA8]">{data.bestSessionEdge}</p>
                </div>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-[#22211E] pt-4 text-xs">
            <span className="text-[#847F75]">Top Performing Strategy</span>
            <button
              type="button"
              onClick={() => onNavigate('strategies')}
              className="flex items-center gap-2 font-medium text-[#E2C27E] hover:text-[#F2DCA5] cursor-pointer"
            >
              <span>{data.topStrategyName}</span>
              <span className="font-mono text-[#4ADEA8]">+{data.topStrategyR.toFixed(1)}R</span>
            </button>
          </div>
        </div>

        {/* 30-Day Consistency Matrix */}
        <div className="surface-panel rounded-xl p-5 flex flex-col justify-between gap-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[#F1EFEA]">Execution Consistency</h3>
            <span className="text-xs text-[#7D786E]">30-day matrix</span>
          </div>

          <div className="rounded-lg border border-[#24231F] bg-[#181815] px-3.5 py-2.5 flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-[#D8D3C8]">
              <span className="font-semibold text-[#E2C27E]">
                Day {selectedDay.dayNumber}
                {selectedDay.isToday ? ' (Today)' : ''}:
              </span>{' '}
              <span className="font-mono tabular-nums">
                {selectedDay.isWeekend
                  ? 'Closed'
                  : formatR(selectedDay.realizedR ?? 0)}
              </span>{' '}
              · {selectedDay.trades} {selectedDay.trades === 1 ? 'trade' : 'trades'} ·{' '}
              {selectedDay.primarySymbol}
            </p>
            <span className="text-[11px] text-[#8F8A80] truncate">{selectedDay.note}</span>
          </div>

          <div className="grid grid-cols-7 gap-1.5" role="group" aria-label="30-day execution matrix">
            {MOCK_CONSISTENCY_DAYS.map((day) => {
              const isSelected = day.dayNumber === selectedDay.dayNumber;
              return (
                <button
                  key={day.dayNumber}
                  type="button"
                  onClick={() => setSelectedDay(day)}
                  className={`flex h-12 flex-col items-center justify-center rounded-md border text-[10px] font-mono tabular-nums transition-colors duration-150 hover:border-[#4A463B] cursor-pointer ${getConsistencyTileStyle(
                    day,
                    isSelected,
                  )}`}
                >
                  <span className="opacity-75">{day.label}</span>
                  <span className="mt-0.5 font-medium">
                    {day.isWeekend
                      ? '—'
                      : day.realizedR === 0
                        ? '0.0R'
                        : `${(day.realizedR ?? 0) > 0 ? '+' : ''}${(day.realizedR ?? 0).toFixed(1)}R`}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#22211E] pt-3 text-[11px] text-[#847F75]">
            <span>Realized R legend</span>
            <div className="flex items-center gap-3">
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#4A2626]" /> Loss
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#2A2823]" /> Flat
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#223B30]" /> Positive
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#265441]" /> High R
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Recent Simulated Executions Accordion */}
      <section className="surface-panel rounded-xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#22211E] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <h3 className="text-sm font-semibold text-[#F1EFEA]">Recent Executions</h3>
            <span className="text-xs text-[#7D786E]">· Simulated log</span>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('paper-trading')}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#E2C27E] hover:text-[#F2DCA5] cursor-pointer whitespace-nowrap"
          >
            <span>Open Paper Trading</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="divide-y divide-[#22211E]">
          {MOCK_RECENT_EXECUTIONS.map((trade) => {
            const expanded = expandedTradeId === trade.id;
            const isWin = trade.netPnl >= 0;
            return (
              <div key={trade.id} className="bg-[#141412]">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => setExpandedTradeId(expanded ? '' : trade.id)}
                  className="flex w-full flex-col gap-3 px-5 py-4 text-left transition-colors hover:bg-[#191815] sm:flex-row sm:items-center sm:justify-between cursor-pointer"
                >
                  <div className="flex items-center gap-3.5 min-w-0">
                    <span
                      className={`w-11 shrink-0 font-mono text-xs font-semibold ${
                        trade.side === 'BUY' ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                      }`}
                    >
                      {trade.side}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="font-semibold text-[#F1EFEA]">{trade.symbol}</span>
                        <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                        <span className="text-[#B5B0A6]">{trade.strategy}</span>
                        <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                        <span className="font-mono text-[#7D786E]">{trade.timestamp}</span>
                      </div>
                      <p className="mt-1 font-mono text-xs tabular-nums text-[#8F8A80]">
                        Entry {formatPrice(trade.entryPrice, trade.symbol === 'US30' ? 0 : 2)} → Exit{' '}
                        {formatPrice(trade.exitPrice, trade.symbol === 'US30' ? 0 : 2)}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-6 sm:justify-end">
                    <div className="text-left sm:text-right">
                      <p className="text-[11px] text-[#7D786E]">Realized R</p>
                      <p
                        className={`font-mono text-sm font-semibold tabular-nums ${
                          isWin ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                        }`}
                      >
                        {formatR(trade.realizedR)}
                      </p>
                    </div>
                    <div className="text-left sm:text-right min-w-[96px]">
                      <p className="text-[11px] text-[#7D786E]">Net P&amp;L</p>
                      <p
                        className={`font-mono text-sm font-semibold tabular-nums ${
                          isWin ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                        }`}
                      >
                        {formatCurrency(trade.netPnl, true)}
                      </p>
                    </div>
                    {expanded ? (
                      <ChevronUp className="h-4 w-4 shrink-0 text-[#8F8A80]" />
                    ) : (
                      <ChevronDown className="h-4 w-4 shrink-0 text-[#8F8A80]" />
                    )}
                  </div>
                </button>

                {expanded && (
                  <div className="border-t border-[#1F1E1B] bg-[#11110F] px-5 py-4 space-y-3">
                    <div className="grid grid-cols-2 gap-4 text-xs sm:grid-cols-4">
                      <div>
                        <p className="text-[#78736A]">Position Size</p>
                        <p className="mt-0.5 font-mono text-[#D8D3C8]">{trade.positionSize}</p>
                      </div>
                      <div>
                        <p className="text-[#78736A]">Duration</p>
                        <p className="mt-0.5 font-mono text-[#D8D3C8]">{trade.duration}</p>
                      </div>
                      <div>
                        <p className="text-[#78736A]">Est. Commission</p>
                        <p className="mt-0.5 font-mono tabular-nums text-[#F27979]">
                          {formatCurrency(trade.commission, true)}
                        </p>
                      </div>
                      <div>
                        <p className="text-[#78736A]">Execution Grade</p>
                        <p className="mt-0.5 font-medium text-[#E2C27E]">{trade.setupGrade}</p>
                      </div>
                    </div>
                    <p className="text-xs leading-relaxed text-[#A29D93]">“{trade.notes}”</p>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}

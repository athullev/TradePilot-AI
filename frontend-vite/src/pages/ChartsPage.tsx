import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type Time,
} from 'lightweight-charts';
import { MOCK_MARKET_QUOTES, generateMockCandles } from '../lib/api/mockData';
import type { ChartTimeframe, IndexSymbol } from '../types/trading';
import { formatPrice, formatSignedNumber } from '../utils/tradingMath';
import {
  DataBadge,
  DataNotice,
  DataStatePanel,
  SectionHeader,
  SegmentedControl,
} from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import { emaOfCloses, formatQuotePrice, toChartCandles, type ChartCandle } from '../lib/api/mappers';
import { SYMBOL_MAP } from '../lib/api/symbols';
import { useMt5Status, useQuoteBars } from '../lib/api/useBackendData';
import { BrokerChart } from '../components/platform/BrokerChart';

interface ChartsPageProps {
  symbol: IndexSymbol;
  onSymbolChange: (symbol: IndexSymbol) => void;
}

const SYMBOL_OPTIONS: { value: IndexSymbol; label: string }[] = [
  { value: 'NAS100', label: 'NAS100' },
  { value: 'US30', label: 'US30' },
];

const TF_OPTIONS: { value: ChartTimeframe; label: string }[] = [
  { value: '1m', label: '1m' },
  { value: '5m', label: '5m' },
  { value: '15m', label: '15m' },
  { value: '1H', label: '1H' },
  { value: '4H', label: '4H' },
];

function MockCharts({ symbol, onSymbolChange }: ChartsPageProps) {
  const [timeframe, setTimeframe] = useState<ChartTimeframe>('5m');
  const [showEma, setShowEma] = useState(true);
  const [showVwap, setShowVwap] = useState(true);
  const [showVolume, setShowVolume] = useState(true);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  const candles = useMemo(() => generateMockCandles(symbol, timeframe), [symbol, timeframe]);
  const lastCandle = candles[candles.length - 1];
  const quote = MOCK_MARKET_QUOTES.find((q) => q.symbol === symbol) ?? MOCK_MARKET_QUOTES[0];

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height: 460,
      layout: {
        background: { type: ColorType.Solid, color: '#121210' },
        textColor: '#9A958B',
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#1E1D1A' },
        horzLines: { color: '#1E1D1A' },
      },
      crosshair: {
        vertLine: { color: '#5D5646', width: 1, labelBackgroundColor: '#25231D' },
        horzLine: { color: '#5D5646', width: 1, labelBackgroundColor: '#25231D' },
      },
      rightPriceScale: {
        borderColor: '#252420',
      },
      timeScale: {
        borderColor: '#252420',
        timeVisible: true,
        secondsVisible: false,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#35B889',
      downColor: '#D95E5E',
      borderUpColor: '#4ADEA8',
      borderDownColor: '#F27979',
      wickUpColor: '#4ADEA8',
      wickDownColor: '#F27979',
    });

    candleSeries.setData(
      candles.map((c) => ({
        time: c.time as Time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );

    if (showVolume) {
      const volSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: 'volume' },
        priceScaleId: 'volume',
      });
      chart.priceScale('volume').applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      });
      volSeries.setData(
        candles.map((c) => ({
          time: c.time as Time,
          value: c.volume,
          color: c.close >= c.open ? 'rgba(74, 222, 168, 0.28)' : 'rgba(242, 121, 121, 0.28)',
        })),
      );
    }

    if (showVwap) {
      const vwapSeries = chart.addSeries(LineSeries, {
        color: '#E2C27E',
        lineWidth: 2,
        priceLineVisible: false,
      });
      vwapSeries.setData(
        candles.map((c) => ({
          time: c.time as Time,
          value: c.vwap,
        })),
      );
    }

    if (showEma) {
      const emaSeries = chart.addSeries(LineSeries, {
        color: '#9BA4B5',
        lineWidth: 1,
        lineStyle: 2,
        priceLineVisible: false,
      });
      emaSeries.setData(
        candles.map((c) => ({
          time: c.time as Time,
          value: c.ema20,
        })),
      );
    }

    chart.timeScale().fitContent();

    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: entry.contentRect.width });
        }
      }
    });
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [candles, showEma, showVwap, showVolume]);

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Simulated OHLC Candles · Mock Prototype Feed"
        title="Charts"
        subtitle="Interactive index workspace with session VWAP, EMA 20, and simulated volume."
        action={
          <div className="flex flex-wrap items-center gap-2.5">
            <SegmentedControl
              options={SYMBOL_OPTIONS}
              value={symbol}
              onChange={onSymbolChange}
              ariaLabel="Chart instrument"
            />
            <SegmentedControl
              options={TF_OPTIONS}
              value={timeframe}
              onChange={setTimeframe}
              ariaLabel="Chart timeframe"
            />
          </div>
        }
      />

      {/* Toolbar & Overlay Toggles */}
      <div className="surface-panel rounded-xl overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-[#22211E] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs">
            <span className="font-semibold text-[#E2C27E]">{symbol}</span>
            <span className="font-mono text-sm font-semibold tabular-nums text-[#F1EFEA]">
              {formatPrice(lastCandle.close, symbol === 'US30' ? 0 : 2)}
            </span>
            <span className="font-mono tabular-nums text-[#8F8A80]">
              O {formatPrice(lastCandle.open, symbol === 'US30' ? 0 : 2)} · H{' '}
              {formatPrice(lastCandle.high, symbol === 'US30' ? 0 : 2)} · L{' '}
              {formatPrice(lastCandle.low, symbol === 'US30' ? 0 : 2)}
            </span>
            <span
              className={`font-mono tabular-nums ${
                lastCandle.delta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
              }`}
            >
              Bar Delta {formatSignedNumber(lastCandle.delta)}
            </span>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => setShowVwap((v) => !v)}
              className={`rounded-md border px-2.5 py-1 font-medium cursor-pointer transition-colors whitespace-nowrap ${
                showVwap
                  ? 'border-[#544A32] bg-[#242016] text-[#E2C27E]'
                  : 'border-[#272622] bg-[#161614] text-[#807B72]'
              }`}
            >
              VWAP
            </button>
            <button
              type="button"
              onClick={() => setShowEma((v) => !v)}
              className={`rounded-md border px-2.5 py-1 font-medium cursor-pointer transition-colors whitespace-nowrap ${
                showEma
                  ? 'border-[#484F5C] bg-[#1B1E24] text-[#C8D0DE]'
                  : 'border-[#272622] bg-[#161614] text-[#807B72]'
              }`}
            >
              EMA 20
            </button>
            <button
              type="button"
              onClick={() => setShowVolume((v) => !v)}
              className={`rounded-md border px-2.5 py-1 font-medium cursor-pointer transition-colors whitespace-nowrap ${
                showVolume
                  ? 'border-[#2B4E40] bg-[#162620] text-[#4ADEA8]'
                  : 'border-[#272622] bg-[#161614] text-[#807B72]'
              }`}
            >
              Volume
            </button>
          </div>
        </div>

        <div ref={containerRef} className="w-full h-[460px]" data-testid="lightweight-chart-container" />
      </div>

      {/* Key Reference Levels */}
      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Session High</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#F1EFEA]">
            {formatPrice(quote.sessionHigh, quote.decimals)}
          </p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Session Low</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#F1EFEA]">
            {formatPrice(quote.sessionLow, quote.decimals)}
          </p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Current VWAP</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#E2C27E]">
            {formatPrice(lastCandle.vwap, quote.decimals)}
          </p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">EMA 20</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#C8D0DE]">
            {formatPrice(lastCandle.ema20, quote.decimals)}
          </p>
        </div>
      </section>
    </div>
  );
}

export function ChartsPage(props: ChartsPageProps) {
  return getRuntimeApiConfig().dataMode === 'mock' ? <MockCharts {...props} /> : <PlatformCharts {...props} />;
}

const CHART_OPTIONS = {
  height: 460,
  layout: {
    background: { type: ColorType.Solid, color: '#121210' },
    textColor: '#9A958B',
    fontFamily: 'JetBrains Mono, monospace',
    fontSize: 11,
  },
  grid: { vertLines: { color: '#1E1D1A' }, horzLines: { color: '#1E1D1A' } },
  crosshair: {
    vertLine: { color: '#5D5646', width: 1 as const, labelBackgroundColor: '#25231D' },
    horzLine: { color: '#5D5646', width: 1 as const, labelBackgroundColor: '#25231D' },
  },
  rightPriceScale: { borderColor: '#252420' },
  timeScale: { borderColor: '#252420', timeVisible: true, secondsVisible: false },
};

function LiveCharts({ symbol, onSymbolChange }: ChartsPageProps) {
  const [timeframe, setTimeframe] = useState<ChartTimeframe>('5m');
  const [showEma, setShowEma] = useState(true);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const bars = useQuoteBars(symbol, timeframe);
  const status = useMt5Status();
  const spec = status.data?.symbol_specs?.[SYMBOL_MAP[symbol].brokerSymbol];
  const digits = spec?.status === 'known' && spec.digits !== null ? spec.digits + 1 : null;

  const candles: ChartCandle[] = useMemo(() => toChartCandles(bars.data?.bars ?? []), [bars.data]);
  const ema = useMemo(() => emaOfCloses(candles, 20), [candles]);
  const last = candles[candles.length - 1];
  const sessionHigh = candles.length ? Math.max(...candles.map((c) => c.high)) : null;
  const sessionLow = candles.length ? Math.min(...candles.map((c) => c.low)) : null;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || candles.length === 0) return;

    const chart = createChart(el, { ...CHART_OPTIONS, width: el.clientWidth });
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#35B889',
      downColor: '#D95E5E',
      borderUpColor: '#4ADEA8',
      borderDownColor: '#F27979',
      wickUpColor: '#4ADEA8',
      wickDownColor: '#F27979',
    });
    candleSeries.setData(candles.map((c) => ({ ...c, time: c.time as Time })));

    if (showEma && ema.length) {
      const emaSeries = chart.addSeries(LineSeries, {
        color: '#9BA4B5',
        lineWidth: 1,
        lineStyle: 2,
        priceLineVisible: false,
      });
      emaSeries.setData(ema.map((p) => ({ time: p.time as Time, value: p.value })));
    }

    chart.timeScale().fitContent();
    const resizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) chart.applyOptions({ width: entry.contentRect.width });
      }
    });
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
    };
  }, [candles, ema, showEma]);

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Quote-derived candles · Broker bid/ask midpoint"
        title="Charts"
        subtitle={`${SYMBOL_MAP[symbol].label}. Candles are built from stored MT5 bid/ask quotes, not traded prices.`}
        action={
          <div className="flex flex-wrap items-center gap-2.5">
            <SegmentedControl options={SYMBOL_OPTIONS} value={symbol} onChange={onSymbolChange} ariaLabel="Chart instrument" />
            <SegmentedControl options={TF_OPTIONS} value={timeframe} onChange={setTimeframe} ariaLabel="Chart timeframe" />
          </div>
        }
      />

      <div className="surface-panel rounded-xl overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-[#22211E] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs">
            <span className="font-semibold text-[#E2C27E]">{symbol}</span>
            <DataBadge kind="quote-derived" label="Midpoint OHLC" />
            {last && (
              <>
                <span className="font-mono text-sm font-semibold tabular-nums text-[#F1EFEA]">
                  {formatQuotePrice(last.close, digits)}
                </span>
                <span className="font-mono tabular-nums text-[#8F8A80]">
                  O {formatQuotePrice(last.open, digits)} · H {formatQuotePrice(last.high, digits)} · L{' '}
                  {formatQuotePrice(last.low, digits)}
                </span>
              </>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              disabled
              title="VWAP needs traded volume, which MT5 CFD quotes do not provide."
              className="rounded-md border border-[#272622] bg-[#161614] px-2.5 py-1 font-medium text-[#5E5A52] line-through cursor-not-allowed whitespace-nowrap"
            >
              VWAP
            </button>
            <button
              type="button"
              onClick={() => setShowEma((v) => !v)}
              className={`rounded-md border px-2.5 py-1 font-medium cursor-pointer transition-colors whitespace-nowrap ${
                showEma ? 'border-[#484F5C] bg-[#1B1E24] text-[#C8D0DE]' : 'border-[#272622] bg-[#161614] text-[#807B72]'
              }`}
            >
              EMA 20
            </button>
            <button
              type="button"
              disabled
              title="Volume is not available: MT5 CFD quotes carry no traded volume."
              className="rounded-md border border-[#272622] bg-[#161614] px-2.5 py-1 font-medium text-[#5E5A52] line-through cursor-not-allowed whitespace-nowrap"
            >
              Volume
            </button>
          </div>
        </div>

        {bars.error && bars.data === null ? (
          <div className="p-5"><DataStatePanel kind="error" message={bars.error} onRetry={bars.refresh} /></div>
        ) : bars.loading && bars.data === null ? (
          <div className="p-5"><DataStatePanel kind="loading" message="Loading quote-derived candles." /></div>
        ) : candles.length === 0 ? (
          <div className="p-5">
            <DataStatePanel
              kind="empty"
              title="No stored quotes in this window"
              message="Candles appear once the backend's MT5 poller has stored quotes for this symbol. Start the backend with MT5 open, or try a longer timeframe."
              onRetry={bars.refresh}
            />
          </div>
        ) : (
          <div ref={containerRef} className="w-full h-[460px]" data-testid="lightweight-chart-container" />
        )}
        {bars.error && bars.data !== null && (
          <p className="border-t border-[#22211E] px-4 py-2 text-xs text-[#F0B35A]" role="alert">
            Refresh failed: {bars.error}. Showing the last candles received.
          </p>
        )}
      </div>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">High (visible bars)</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#F1EFEA]">{formatQuotePrice(sessionHigh, digits)}</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Low (visible bars)</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#F1EFEA]">{formatQuotePrice(sessionLow, digits)}</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">VWAP</p>
          <div className="mt-1.5"><DataBadge kind="unavailable" label="Needs traded volume" /></div>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">EMA 20 (midpoint closes)</p>
          <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-[#C8D0DE]">
            {formatQuotePrice(ema.length ? ema[ema.length - 1].value : null, digits)}
          </p>
        </div>
      </section>

      <DataNotice>
        {(bars.data?.notes ?? []).join(' ') ||
          'Candles are the open/high/low/close of the broker bid/ask midpoint from stored MT5 quotes. No volume.'}{' '}
        Bars are aligned to UTC. Periods without stored quotes have no candle.
      </DataNotice>
    </div>
  );
}

type ChartSource = 'broker' | 'quote';

function PlatformCharts(props: ChartsPageProps) {
  const [source, setSource] = useState<ChartSource>('broker');
  return (
    <div className="space-y-6">
      {source === 'broker' && (
        <SectionHeader
          meta="Broker OHLC · MT5 copy_rates · live updates"
          title="Charts"
          subtitle="Any watchlist instrument, M1 to D1, with value-area levels and open-position entry/SL/TP."
          action={<SegmentedControl options={[{ value: 'broker' as ChartSource, label: 'Broker OHLC' }, { value: 'quote' as ChartSource, label: 'Quote midpoint (USTEC/US30)' }]}
                                    value={source} onChange={setSource} ariaLabel="Chart source" />}
        />
      )}
      {source === 'broker' ? <BrokerChart /> : (
        <>
          <SegmentedControl options={[{ value: 'broker' as ChartSource, label: 'Broker OHLC' }, { value: 'quote' as ChartSource, label: 'Quote midpoint (USTEC/US30)' }]}
                            value={source} onChange={setSource} ariaLabel="Chart source" />
          <LiveCharts {...props} />
        </>
      )}
    </div>
  );
}

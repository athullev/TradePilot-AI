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
import { SectionHeader, SegmentedControl } from '../components/ui/Primitives';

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

export function ChartsPage({ symbol, onSymbolChange }: ChartsPageProps) {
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

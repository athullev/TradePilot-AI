import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CandlestickSeries,
  ColorType,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type Time,
} from 'lightweight-charts';
import { DataBadge, DataNotice, DataStatePanel, SegmentedControl } from '../ui/Primitives';
import {
  BROKER_TIMEFRAMES,
  fmtPrice,
  useAmt,
  useCandles,
  usePositions,
  useWatchlist,
  type BrokerBar,
  type BrokerTimeframe,
} from '../../lib/api/platform';
import { emaOfCloses } from '../../lib/api/mappers';

const CHART_SYMBOL_KEY = 'tradepilot.chartSymbol';

export function getChartSymbol(): string | null {
  try {
    return globalThis.localStorage?.getItem(CHART_SYMBOL_KEY) ?? null;
  } catch {
    return null;
  }
}

export function setChartSymbol(symbol: string): void {
  try {
    globalThis.localStorage?.setItem(CHART_SYMBOL_KEY, symbol);
  } catch {
    /* ignore */
  }
}

const OPTIONS = {
  height: 480,
  layout: { background: { type: ColorType.Solid, color: '#121210' }, textColor: '#9A958B', fontFamily: 'JetBrains Mono, monospace', fontSize: 11 },
  grid: { vertLines: { color: '#1E1D1A' }, horzLines: { color: '#1E1D1A' } },
  rightPriceScale: { borderColor: '#252420' },
  timeScale: { borderColor: '#252420', timeVisible: true, secondsVisible: false },
};

const TF_OPTIONS = BROKER_TIMEFRAMES.map((tf) => ({ value: tf, label: tf }));

export function BrokerChart() {
  const watch = useWatchlist();
  const symbols = useMemo(() => (watch.data?.watchlist ?? []).map((w) => w.symbol), [watch.data]);
  const [symbol, setSymbol] = useState<string | null>(getChartSymbol());
  const [timeframe, setTimeframe] = useState<BrokerTimeframe>('M5');
  const [showLevels, setShowLevels] = useState(true);
  const [showEma, setShowEma] = useState(true);

  useEffect(() => {
    if (symbols.length && (!symbol || !symbols.includes(symbol))) setSymbol(symbols[0]);
  }, [symbols, symbol]);

  const candles = useCandles(symbol, timeframe);
  const amt = useAmt(symbol);
  const positions = usePositions();
  const quote = watch.data?.quotes.find((q) => q.symbol === symbol);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const emaRef = useRef<ISeriesApi<'Line'> | null>(null);
  const linesRef = useRef<IPriceLine[]>([]);
  const lastKeyRef = useRef<string>('');

  const bars: BrokerBar[] = candles.data?.bars ?? [];

  // Create the chart once per symbol/timeframe.
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = createChart(el, { ...OPTIONS, width: el.clientWidth });
    seriesRef.current = chart.addSeries(CandlestickSeries, {
      upColor: '#35B889', downColor: '#D95E5E', borderUpColor: '#4ADEA8', borderDownColor: '#F27979',
      wickUpColor: '#4ADEA8', wickDownColor: '#F27979',
    });
    emaRef.current = chart.addSeries(LineSeries, { color: '#9BA4B5', lineWidth: 1, lineStyle: 2, priceLineVisible: false });
    chartRef.current = chart;
    lastKeyRef.current = '';
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) if (entry.contentRect.width > 0) chart.applyOptions({ width: entry.contentRect.width });
    });
    observer.observe(el);
    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      emaRef.current = null;
      linesRef.current = [];
    };
  }, [symbol, timeframe, bars.length > 0]);

  // Update data in place (no flicker): full set on first load, then update().
  useEffect(() => {
    const series = seriesRef.current;
    if (!series || !bars.length) return;
    const key = `${symbol}|${timeframe}`;
    const data = bars.map((b) => ({ time: b.time as Time, open: b.open, high: b.high, low: b.low, close: b.close }));
    if (lastKeyRef.current !== key) {
      series.setData(data);
      chartRef.current?.timeScale().fitContent();
      lastKeyRef.current = key;
    } else {
      for (const bar of data.slice(-3)) series.update(bar);
    }
    const ema = emaOfCloses(bars.map((b) => ({ ...b, time: b.time })), 20);
    emaRef.current?.setData(showEma ? ema.map((p) => ({ time: p.time as Time, value: p.value })) : []);
  }, [bars, symbol, timeframe, showEma]);

  // Price lines: value area levels and open-position entry/SL/TP.
  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    linesRef.current.forEach((line) => series.removePriceLine(line));
    linesRef.current = [];
    const add = (price: number | null | undefined, title: string, color: string, style = LineStyle.Dashed) => {
      if (price === null || price === undefined || !Number.isFinite(price)) return;
      linesRef.current.push(series.createPriceLine({ price, title, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true }));
    };
    if (showLevels && amt.data) {
      const p = amt.data.previous_profile;
      const c = amt.data.current_profile;
      if (p) { add(p.poc, 'prior POC', '#E2C27E'); add(p.vah, 'prior VAH', '#8C7646'); add(p.val, 'prior VAL', '#8C7646'); }
      if (c) { add(c.poc, 'POC', '#F5D58F', LineStyle.Solid); add(c.vah, 'VAH', '#B89A5C', LineStyle.Dotted); add(c.val, 'VAL', '#B89A5C', LineStyle.Dotted); }
    }
    for (const position of positions.data?.positions ?? []) {
      if (position.symbol !== symbol) continue;
      add(position.entry_price, `${position.side.toUpperCase()} #${position.ticket}`, '#C8D0DE', LineStyle.Solid);
      add(position.stop_loss, 'SL', '#F27979');
      add(position.take_profit, 'TP', '#4ADEA8');
    }
  }, [amt.data, positions.data, symbol, showLevels, bars.length]);

  if (watch.error && !watch.data) return <DataStatePanel kind="error" message={watch.error} onRetry={watch.refresh} />;

  const toggle = (on: boolean, label: string, fn: () => void) => (
    <button type="button" onClick={fn}
            className={`rounded-md border px-2.5 py-1 text-xs font-medium cursor-pointer ${on ? 'border-[#544A32] bg-[#242016] text-[#E2C27E]' : 'border-[#272622] bg-[#161614] text-[#807B72]'}`}>
      {label}
    </button>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2.5">
        <select aria-label="Chart instrument" value={symbol ?? ''} onChange={(e) => { setSymbol(e.target.value); setChartSymbol(e.target.value); }}
                className="rounded-md border border-[#272622] bg-[#11110F] px-2 py-1.5 text-xs text-[#E2C27E]">
          {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <SegmentedControl options={TF_OPTIONS} value={timeframe} onChange={setTimeframe} ariaLabel="Chart timeframe" />
        {toggle(showLevels, 'POC / VAH / VAL', () => setShowLevels((v) => !v))}
        {toggle(showEma, 'EMA 20', () => setShowEma((v) => !v))}
        <button type="button" disabled title="MT5 provides tick counts, not traded volume, for these instruments."
                className="rounded-md border border-[#272622] bg-[#161614] px-2.5 py-1 text-xs text-[#5E5A52] line-through cursor-not-allowed">Volume</button>
      </div>

      <div className="surface-panel rounded-xl overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-[#22211E] px-4 py-3 text-xs">
          <span className="font-semibold text-[#E2C27E]">{symbol ?? '—'}</span>
          <DataBadge kind="live" label="Broker OHLC" />
          {quote && (
            <>
              <span className="font-mono text-[#F1EFEA]">Bid {fmtPrice(quote.bid, quote.digits)}</span>
              <span className="font-mono text-[#F1EFEA]">Ask {fmtPrice(quote.ask, quote.digits)}</span>
              <span className="text-[#847F75]">{quote.status === 'fresh' ? 'live' : quote.status}</span>
            </>
          )}
          {candles.data && <span className="text-[#847F75]">{candles.data.bars.length} bars · {candles.data.gaps.count} gaps (market closures listed, never filled)</span>}
        </div>
        {candles.error && !candles.data ? (
          <div className="p-5"><DataStatePanel kind="error" message={candles.error} onRetry={candles.refresh} /></div>
        ) : !candles.data ? (
          <div className="p-5"><DataStatePanel kind="loading" message="Loading broker candles." /></div>
        ) : candles.data.bars.length === 0 ? (
          <div className="p-5"><DataStatePanel kind="empty" title="No bars" message={candles.data.message ?? 'MT5 returned no bars for this symbol and timeframe.'} /></div>
        ) : (
          <div ref={containerRef} className="w-full h-[480px]" data-testid="broker-chart" />
        )}
        {candles.error && candles.data && (
          <p className="border-t border-[#22211E] px-4 py-2 text-xs text-[#F0B35A]" role="alert">Refresh failed: {candles.error}. Showing the last bars received.</p>
        )}
      </div>
      <DataNotice>
        {(candles.data?.notes ?? []).join(' ')} Levels: prior/current session value area from the Market Profile (TPO) of broker M30 bars.
        Entry, SL and TP lines show open MT5 positions on this symbol. Updates every 5 s without reloading.
      </DataNotice>
    </div>
  );
}

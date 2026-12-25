import { useMemo, useState } from 'react';
import { ArrowUpRight, Search } from 'lucide-react';
import { MOCK_MARKET_QUOTES } from '../lib/api/mockData';
import type { IndexSymbol, MarketQuote, NavPageId } from '../types/trading';
import { formatPrice, formatSignedNumber } from '../utils/tradingMath';
import {
  DataBadge,
  DataNotice,
  DataStatePanel,
  MiniSparkline,
  SectionHeader,
  SegmentedControl,
} from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import { formatAge, formatQuotePrice } from '../lib/api/mappers';
import { SYMBOL_MAP } from '../lib/api/symbols';
import { useLiveQuotes } from '../lib/api/useBackendData';
import { NOT_FROM_QUOTES, QuoteFreshnessBadge } from '../components/live/LiveQuoteBits';
import { InstrumentSearchPanel, WatchlistTable } from '../components/platform/PlatformPanels';
import { setChartSymbol } from '../components/platform/BrokerChart';

interface MarketWatchPageProps {
  onSelectChartSymbol: (symbol: IndexSymbol) => void;
  onNavigate: (page: NavPageId) => void;
}

type CategoryFilter = 'All' | MarketQuote['category'];

const FILTER_OPTIONS: { value: CategoryFilter; label: string }[] = [
  { value: 'All', label: 'All' },
  { value: 'Core Index', label: 'Core Indices' },
  { value: 'Micro Futures', label: 'Micros' },
  { value: 'Cross-Asset', label: 'Cross-Asset' },
];

function MockMarketWatch({ onSelectChartSymbol, onNavigate }: MarketWatchPageProps) {
  const [category, setCategory] = useState<CategoryFilter>('All');
  const [query, setQuery] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState<string>('NAS100');

  const filteredQuotes = useMemo(() => {
    const q = query.trim().toLowerCase();
    return MOCK_MARKET_QUOTES.filter((item) => {
      if (category !== 'All' && item.category !== category) return false;
      if (!q) return true;
      return (
        item.symbol.toLowerCase().includes(q) ||
        item.displayName.toLowerCase().includes(q)
      );
    });
  }, [category, query]);

  const activeQuote =
    filteredQuotes.find((q) => q.symbol === selectedSymbol) ??
    filteredQuotes[0] ??
    MOCK_MARKET_QUOTES[0];

  const openChart = (symbol: string) => {
    const mapped: IndexSymbol = symbol.includes('US30') || symbol.includes('YM') ? 'US30' : 'NAS100';
    onSelectChartSymbol(mapped);
    onNavigate('charts');
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Simulated Quotes · Mock Prototype Feed"
        title="Market Watch"
        subtitle="Track NASDAQ, US30, micro futures, and cross-asset volatility drivers."
        action={
          <SegmentedControl
            options={FILTER_OPTIONS}
            value={category}
            onChange={setCategory}
            ariaLabel="Filter market watch instruments"
          />
        }
      />

      {/* Search bar */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#767168]" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by symbol or name..."
            aria-label="Filter instruments"
            className="w-full rounded-lg border border-[#262522] bg-[#141412] py-2 pl-9 pr-3 text-sm text-[#F1EFEA] placeholder:text-[#706B62] focus:border-[#C9A65C] focus:outline-none"
          />
        </div>
        <p className="text-xs text-[#847F75]">
          Showing {filteredQuotes.length} simulated instruments
        </p>
      </div>

      {/* Main Watch Table + Detail Rail */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="surface-panel rounded-xl overflow-hidden xl:col-span-2">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#22211E] bg-[#11110F] text-[#7F7A70]">
                  <th className="py-3 pl-5 pr-3 font-medium">Instrument</th>
                  <th className="py-3 px-3 text-right font-medium">Last</th>
                  <th className="py-3 px-3 text-right font-medium">Change</th>
                  <th className="hidden py-3 px-3 text-right font-medium sm:table-cell">VWAP</th>
                  <th className="hidden py-3 px-3 text-right font-medium md:table-cell">Delta</th>
                  <th className="hidden py-3 px-3 text-center font-medium sm:table-cell">Trend</th>
                  <th className="py-3 pl-3 pr-5 text-right font-medium">Chart</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1F1E1B]">
                {filteredQuotes.map((q) => {
                  const pos = q.changePts >= 0;
                  const isSel = activeQuote?.symbol === q.symbol;
                  return (
                    <tr
                      key={q.symbol}
                      onClick={() => setSelectedSymbol(q.symbol)}
                      className={`cursor-pointer transition-colors ${
                        isSel ? 'bg-[#1D1B17]' : 'hover:bg-[#171614]'
                      }`}
                    >
                      <td className="py-3.5 pl-5 pr-3">
                        <p className="font-semibold text-[#F1EFEA]">{q.symbol}</p>
                        <p className="mt-0.5 text-[11px] text-[#7E796F]">{q.displayName}</p>
                      </td>
                      <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#F1EFEA]">
                        {formatPrice(q.lastPrice, q.decimals)}
                      </td>
                      <td
                        className={`py-3.5 px-3 text-right font-mono tabular-nums ${
                          pos ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                        }`}
                      >
                        <p>{formatSignedNumber(q.changePts, q.decimals)}</p>
                        <p className="text-[11px] opacity-85">
                          {pos ? '+' : ''}
                          {q.changePct.toFixed(2)}%
                        </p>
                      </td>
                      <td className="hidden py-3.5 px-3 text-right font-mono tabular-nums text-[#B5B0A6] sm:table-cell">
                        {formatPrice(q.vwap, q.decimals)}
                      </td>
                      <td
                        className={`hidden py-3.5 px-3 text-right font-mono tabular-nums md:table-cell ${
                          q.sessionDelta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                        }`}
                      >
                        {formatSignedNumber(q.sessionDelta)}
                      </td>
                      <td className="hidden py-3.5 px-3 sm:table-cell">
                        <div className="flex justify-center">
                          <MiniSparkline data={q.sparkline} positive={pos} height={26} />
                        </div>
                      </td>
                      <td className="py-3.5 pl-3 pr-5 text-right">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            openChart(q.symbol);
                          }}
                          aria-label={`Open ${q.symbol} chart`}
                          className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[#2A2823] bg-[#171714] text-[#C9A65C] hover:border-[#4A4332] hover:bg-[#211E17] cursor-pointer"
                        >
                          <ArrowUpRight className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
                {filteredQuotes.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-sm text-[#847F75]">
                      No instruments match your current filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Selected Instrument Detail Panel */}
        {activeQuote && (
          <aside className="surface-panel rounded-xl p-5 flex flex-col justify-between gap-5">
            <div>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs text-[#C9A65C]">{activeQuote.category}</p>
                  <h2 className="mt-1 text-xl font-semibold text-[#F1EFEA]">
                    {activeQuote.symbol}
                  </h2>
                  <p className="text-xs text-[#8F8A80]">{activeQuote.displayName}</p>
                </div>
                <span
                  className={`text-xs font-medium ${
                    activeQuote.bias === 'Bullish'
                      ? 'text-[#4ADEA8]'
                      : activeQuote.bias === 'Bearish'
                        ? 'text-[#F27979]'
                        : 'text-[#C9A65C]'
                  }`}
                >
                  {activeQuote.bias} bias
                </span>
              </div>

              <div className="mt-5 flex items-baseline gap-3">
                <span className="font-mono text-3xl font-semibold tabular-nums text-[#F1EFEA]">
                  {formatPrice(activeQuote.lastPrice, activeQuote.decimals)}
                </span>
                <span
                  className={`font-mono text-xs tabular-nums ${
                    activeQuote.changePts >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                  }`}
                >
                  {activeQuote.changePct >= 0 ? '+' : ''}
                  {activeQuote.changePct.toFixed(2)}%
                </span>
              </div>

              {/* Intraday Range Bar */}
              <div className="mt-5 space-y-1.5">
                <div className="flex justify-between text-[11px] font-mono tabular-nums text-[#847F75]">
                  <span>Low {formatPrice(activeQuote.sessionLow, activeQuote.decimals)}</span>
                  <span>High {formatPrice(activeQuote.sessionHigh, activeQuote.decimals)}</span>
                </div>
                <div className="relative h-2 w-full rounded-full bg-[#24231F]">
                  <div
                    className="h-full rounded-full bg-[#E2C27E]"
                    style={{
                      width: `${Math.min(
                        100,
                        Math.max(
                          4,
                          ((activeQuote.lastPrice - activeQuote.sessionLow) /
                            Math.max(activeQuote.sessionHigh - activeQuote.sessionLow, 0.0001)) *
                            100,
                        ),
                      )}%`,
                    }}
                  />
                </div>
              </div>

              <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-[#22211E] pt-4 text-xs">
                <div>
                  <dt className="text-[#78736A]">Bid</dt>
                  <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                    {formatPrice(activeQuote.bid, activeQuote.decimals)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#78736A]">Ask</dt>
                  <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                    {formatPrice(activeQuote.ask, activeQuote.decimals)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#78736A]">Spread</dt>
                  <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                    {formatPrice(activeQuote.spread, activeQuote.decimals)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#78736A]">Session Volume</dt>
                  <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                    {activeQuote.volume.toLocaleString('en-US')}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={() => openChart(activeQuote.symbol)}
                className="w-full rounded-lg bg-[#E2C27E] px-4 py-2 text-xs font-semibold text-[#11100C] hover:bg-[#ECD195] transition-colors cursor-pointer"
              >
                Open Interactive Chart
              </button>
              <button
                type="button"
                onClick={() => onNavigate('order-flow')}
                className="w-full rounded-lg border border-[#2C2A24] bg-[#191815] px-4 py-2 text-xs font-medium text-[#D8D3C8] hover:border-[#3E3A30] cursor-pointer"
              >
                Inspect Order Flow
              </button>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

export function MarketWatchPage(props: MarketWatchPageProps) {
  return getRuntimeApiConfig().dataMode === 'mock' ? <MockMarketWatch {...props} /> : <PlatformMarketWatch {...props} />;
}

function LiveMarketWatch({ onSelectChartSymbol, onNavigate }: MarketWatchPageProps) {
  const { quotes, status, loading, error, refresh } = useLiveQuotes();
  const [selected, setSelected] = useState<IndexSymbol>('NAS100');
  const active = quotes.find((q) => q.symbol === selected) ?? quotes[0];

  const openChart = (symbol: IndexSymbol) => {
    onSelectChartSymbol(symbol);
    onNavigate('charts');
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Live MT5 Quotes · Read-only broker feed"
        title="Market Watch"
        subtitle="Bid/ask quotes for the NAS100 (USTEC) and US30 CFDs, polled from your MT5 terminal by the backend."
        action={<DataBadge kind="live" label="MT5 bid/ask" />}
      />

      {error && status.data === null ? (
        <DataStatePanel kind="error" message={error} onRetry={refresh} />
      ) : loading ? (
        <DataStatePanel kind="loading" message="Fetching MT5 status from the backend." />
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
          <div className="surface-panel rounded-xl overflow-hidden xl:col-span-2">
            {error && (
              <div className="border-b border-[#22211E] px-5 py-2 text-xs text-[#F0B35A]" role="alert">
                Refresh failed: {error}. Showing the last values received.
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#22211E] bg-[#11110F] text-[#7F7A70]">
                    <th className="py-3 pl-5 pr-3 font-medium">Instrument</th>
                    <th className="py-3 px-3 text-right font-medium">Bid</th>
                    <th className="py-3 px-3 text-right font-medium">Ask</th>
                    <th className="hidden py-3 px-3 text-right font-medium sm:table-cell">Spread</th>
                    <th className="hidden py-3 px-3 text-right font-medium md:table-cell">Last tick</th>
                    <th className="py-3 px-3 text-center font-medium">Status</th>
                    <th className="py-3 pl-3 pr-5 text-right font-medium">Chart</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1F1E1B]">
                  {quotes.map((q) => {
                    const isSel = active?.symbol === q.symbol;
                    return (
                      <tr
                        key={q.symbol}
                        onClick={() => setSelected(q.symbol)}
                        className={`cursor-pointer transition-colors ${isSel ? 'bg-[#1D1B17]' : 'hover:bg-[#171614]'}`}
                      >
                        <td className="py-3.5 pl-5 pr-3">
                          <p className="font-semibold text-[#F1EFEA]">{q.symbol}</p>
                          <p className="mt-0.5 text-[11px] text-[#7E796F]">{SYMBOL_MAP[q.symbol].label}</p>
                        </td>
                        <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#F1EFEA]">
                          {formatQuotePrice(q.bid, q.digits)}
                        </td>
                        <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#F1EFEA]">
                          {formatQuotePrice(q.ask, q.digits)}
                        </td>
                        <td className="hidden py-3.5 px-3 text-right font-mono tabular-nums text-[#B5B0A6] sm:table-cell">
                          {formatQuotePrice(q.spread, q.digits)}
                        </td>
                        <td className="hidden py-3.5 px-3 text-right font-mono tabular-nums text-[#B5B0A6] md:table-cell">
                          {formatAge(q.ageSeconds)}
                        </td>
                        <td className="py-3.5 px-3 text-center">
                          <QuoteFreshnessBadge quote={q} />
                        </td>
                        <td className="py-3.5 pl-3 pr-5 text-right">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              openChart(q.symbol);
                            }}
                            aria-label={`Open ${q.symbol} chart`}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[#2A2823] bg-[#171714] text-[#C9A65C] hover:border-[#4A4332] hover:bg-[#211E17] cursor-pointer"
                          >
                            <ArrowUpRight className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="border-t border-[#22211E] p-4">
              <DataNotice>{NOT_FROM_QUOTES}</DataNotice>
            </div>
          </div>

          {active && (
            <aside className="surface-panel rounded-xl p-5 flex flex-col justify-between gap-5">
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-xs text-[#C9A65C]">CFD · MT5 {active.brokerSymbol}</p>
                    <h2 className="mt-1 text-xl font-semibold text-[#F1EFEA]">{active.symbol}</h2>
                    <p className="text-xs text-[#8F8A80]">{SYMBOL_MAP[active.symbol].label}</p>
                  </div>
                  <QuoteFreshnessBadge quote={active} />
                </div>

                <div className="mt-5 flex items-baseline gap-3">
                  <span className="font-mono text-3xl font-semibold tabular-nums text-[#F1EFEA]">
                    {formatQuotePrice(active.mid, active.digits === null ? null : active.digits + 1)}
                  </span>
                  <span className="text-xs text-[#847F75]">bid/ask midpoint</span>
                </div>

                <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-[#22211E] pt-4 text-xs">
                  <div>
                    <dt className="text-[#78736A]">Bid</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">{formatQuotePrice(active.bid, active.digits)}</dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Ask</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">{formatQuotePrice(active.ask, active.digits)}</dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Spread</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">{formatQuotePrice(active.spread, active.digits)}</dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Broker tick time (UTC)</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                      {active.lastTickTime ? active.lastTickTime.replace('T', ' ').slice(0, 19) : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Tick size</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-[#ECE8DF]">
                      {active.spec?.status === 'known' ? active.spec.tick_size : 'Unknown'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Broker trade mode</dt>
                    <dd className="mt-0.5 text-[#ECE8DF]">{active.spec?.trade_mode_name ?? 'Unknown'}</dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Session volume</dt>
                    <dd className="mt-0.5"><DataBadge kind="unavailable" label="Not in quote feed" /></dd>
                  </div>
                  <div>
                    <dt className="text-[#78736A]">Poller</dt>
                    <dd className="mt-0.5 text-[#ECE8DF]">{active.pollerStatus ?? '—'}</dd>
                  </div>
                </dl>
                {active.spec?.status === 'unknown' && (
                  <p className="mt-3 text-[11px] text-[#847F75]">Broker specification unknown: {active.spec.reason}</p>
                )}
              </div>

              <div className="flex flex-col gap-2">
                <button
                  type="button"
                  onClick={() => openChart(active.symbol)}
                  className="w-full rounded-lg bg-[#E2C27E] px-4 py-2 text-xs font-semibold text-[#11100C] hover:bg-[#ECD195] transition-colors cursor-pointer"
                >
                  Open Quote Chart
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('order-flow')}
                  className="w-full rounded-lg border border-[#2C2A24] bg-[#191815] px-4 py-2 text-xs font-medium text-[#D8D3C8] hover:border-[#3E3A30] cursor-pointer"
                >
                  Time-at-Price Profile
                </button>
              </div>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}

function PlatformMarketWatch(props: MarketWatchPageProps) {
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Live MT5 quotes · all discovered instruments"
        title="Market Watch"
        subtitle="Search every instrument the terminal exposes, add it to the watchlist to stream it, and open it on the chart."
        action={selected ? (
          <button type="button" onClick={() => { setChartSymbol(selected); props.onNavigate('charts'); }}
                  className="rounded-lg bg-[#E2C27E] px-3.5 py-1.5 text-xs font-semibold text-[#11100C] cursor-pointer">
            Chart {selected}
          </button>
        ) : undefined}
      />
      <WatchlistTable selected={selected} onSelect={setSelected} />
      <InstrumentSearchPanel />
      <details className="surface-panel rounded-xl p-4">
        <summary className="cursor-pointer text-xs text-[#B5B0A6]">USTEC / US30 CFD quote detail (legacy quote store)</summary>
        <div className="mt-4"><LiveMarketWatch {...props} /></div>
      </details>
    </div>
  );
}

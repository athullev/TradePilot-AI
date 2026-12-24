import { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  MOCK_FOOTPRINT_BY_SYMBOL,
  MOCK_ORDER_FLOW_TAPE,
} from '../lib/api/mockData';
import type { IndexSymbol } from '../types/trading';
import { formatPrice, formatSignedNumber } from '../utils/tradingMath';
import {
  DataBadge,
  DataNotice,
  DataStatePanel,
  SectionHeader,
  SegmentedControl,
} from '../components/ui/Primitives';
import { getRuntimeApiConfig, REFRESH_MS } from '../lib/api/config';
import { formatQuotePrice } from '../lib/api/mappers';
import { SYMBOL_MAP } from '../lib/api/symbols';
import { liveService, type TpoSegment } from '../lib/api/tradingService';
import { useResource, useTpoProfile } from '../lib/api/useBackendData';
import type { TpoResponse } from '../lib/api/backendTypes';
import { ProvenancePanel } from '../components/platform/AmtWorkspace';

const SYMBOL_OPTIONS: { value: IndexSymbol; label: string }[] = [
  { value: 'NAS100', label: 'NAS100' },
  { value: 'US30', label: 'US30' },
];

function MockOrderFlow() {
  const [symbol, setSymbol] = useState<IndexSymbol>('NAS100');
  const [biasFilter, setBiasFilter] = useState<'All' | 'Bullish' | 'Bearish'>('All');

  const footprint = MOCK_FOOTPRINT_BY_SYMBOL[symbol];
  const maxVol = useMemo(
    () => Math.max(...footprint.map((l) => Math.max(l.bidVol, l.askVol)), 1),
    [footprint],
  );

  const cvdSeries = useMemo(() => {
    const times = ['09:30', '09:45', '10:00', '10:15', '10:30', '10:45', '11:00', '11:30', '12:00', '12:30'];
    const deltas =
      symbol === 'NAS100'
        ? [-420, -180, 620, 1240, 1890, 1520, 2680, 3410, 4120, 4820]
        : [180, 90, -240, -610, -480, -820, -950, -1080, -1160, -1240];
    return times.map((time, i) => ({ time, delta: deltas[i] }));
  }, [symbol]);

  const filteredTape = useMemo(
    () =>
      MOCK_ORDER_FLOW_TAPE.filter((ev) => {
        if (ev.symbol !== symbol) return false;
        if (biasFilter !== 'All' && ev.side !== biasFilter) return false;
        return true;
      }),
    [symbol, biasFilter],
  );

  const totalDelta = footprint.reduce((acc, row) => acc + row.delta, 0);
  const pocRow = footprint.find((r) => r.isPoc) ?? footprint[0];
  const decimals = symbol === 'US30' ? 0 : 1;

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Simulated Depth & Delta · Mock Prototype Feed"
        title="Order Flow"
        subtitle="Inspect bid/ask imbalances, developing POC, cumulative volume delta, and institutional tape events."
        action={
          <SegmentedControl
            options={SYMBOL_OPTIONS}
            value={symbol}
            onChange={setSymbol}
            ariaLabel="Order flow instrument"
          />
        }
      />

      {/* Summary Strip */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Ladder Net Delta</p>
          <p
            className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${
              totalDelta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
            }`}
          >
            {formatSignedNumber(totalDelta)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Contracts across active range</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Developing POC</p>
          <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#E2C27E]">
            {formatPrice(pocRow.price, decimals)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Highest traded node</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Dominant Flow Bias</p>
          <p
            className={`mt-1 text-2xl font-semibold ${
              totalDelta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
            }`}
          >
            {totalDelta >= 0 ? 'Buyers Aggressive' : 'Sellers Aggressive'}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Simulated footprint summary</p>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* Volume Footprint Ladder */}
        <section className="surface-panel rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Price Ladder Footprint</h2>
            <span className="text-xs text-[#7D786E]">Bid × Ask · Delta</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs font-mono tabular-nums">
              <thead>
                <tr className="border-b border-[#22211E] text-[#7D786E]">
                  <th className="py-2 text-left font-medium">Price</th>
                  <th className="py-2 text-right font-medium">Bid Vol</th>
                  <th className="py-2 px-3 text-center font-medium">Profile</th>
                  <th className="py-2 text-left font-medium">Ask Vol</th>
                  <th className="py-2 text-right font-medium">Delta</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E1D1A]">
                {footprint.map((row) => {
                  const bidPct = Math.round((row.bidVol / maxVol) * 100);
                  const askPct = Math.round((row.askVol / maxVol) * 100);
                  return (
                    <tr
                      key={row.price}
                      className={row.isPoc ? 'bg-[#211E15]' : row.isValueArea ? 'bg-[#161614]' : ''}
                    >
                      <td className="py-2 pr-2 font-medium text-[#ECE8DF]">
                        {formatPrice(row.price, decimals)}
                        {row.isPoc && (
                          <span className="ml-1.5 text-[10px] font-sans text-[#E2C27E]">POC</span>
                        )}
                      </td>
                      <td
                        className={`py-2 text-right ${
                          row.imbalance === 'sell' ? 'font-semibold text-[#F27979]' : 'text-[#A29D93]'
                        }`}
                      >
                        {row.bidVol}
                      </td>
                      <td className="py-2 px-3 w-[120px]">
                        <div className="flex items-center gap-0.5">
                          <div className="flex flex-1 justify-end">
                            <div
                              className="h-2 rounded-l-sm bg-[#C95C5C]/70"
                              style={{ width: `${bidPct}%` }}
                            />
                          </div>
                          <div className="flex flex-1 justify-start">
                            <div
                              className="h-2 rounded-r-sm bg-[#38B889]/75"
                              style={{ width: `${askPct}%` }}
                            />
                          </div>
                        </div>
                      </td>
                      <td
                        className={`py-2 text-left ${
                          row.imbalance === 'buy' ? 'font-semibold text-[#4ADEA8]' : 'text-[#A29D93]'
                        }`}
                      >
                        {row.askVol}
                      </td>
                      <td
                        className={`py-2 text-right ${
                          row.delta >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                        }`}
                      >
                        {formatSignedNumber(row.delta)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        {/* Cumulative Volume Delta Chart */}
        <section className="surface-panel rounded-xl p-5 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-sm font-semibold text-[#F1EFEA]">Cumulative Volume Delta (CVD)</h2>
              <p className="mt-0.5 text-xs text-[#847F75]">Simulated net aggressive flow across NY session</p>
            </div>
          </div>

          <div className="h-[300px] w-full flex-1">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={cvdSeries} margin={{ top: 10, right: 20, left: -12, bottom: 0 }}>
                <defs>
                  <linearGradient id="cvdPos" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={symbol === 'NAS100' ? '#4ADEA8' : '#F27979'} stopOpacity={0.28} />
                    <stop offset="100%" stopColor={symbol === 'NAS100' ? '#4ADEA8' : '#F27979'} stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#22211E" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="time"
                  axisLine={false}
                  tickLine={false}
                  padding={{ left: 8, right: 12 }}
                  tick={{ fill: '#7D786E', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#7D786E', fontSize: 11, fontFamily: 'JetBrains Mono' }}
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
                  formatter={(v: unknown) => [formatSignedNumber(Number(v ?? 0)), 'CVD']}
                />
                <Area
                  type="monotone"
                  dataKey="delta"
                  stroke={symbol === 'NAS100' ? '#4ADEA8' : '#F27979'}
                  strokeWidth={2}
                  fill="url(#cvdPos)"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Institutional Event Tape */}
      <section className="surface-panel rounded-xl overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-[#22211E] px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Notable Order Flow Tape</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">Simulated absorption, sweeps, and divergence events</p>
          </div>
          <SegmentedControl
            options={[
              { value: 'All', label: 'All' },
              { value: 'Bullish', label: 'Bullish' },
              { value: 'Bearish', label: 'Bearish' },
            ]}
            value={biasFilter}
            onChange={setBiasFilter}
            ariaLabel="Filter order flow tape"
          />
        </div>

        <div className="divide-y divide-[#1F1E1B]">
          {filteredTape.map((ev) => (
            <div key={ev.id} className="flex flex-col gap-2 px-5 py-3.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-mono text-[#7D786E]">{ev.time}</span>
                  <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                  <span className="font-semibold text-[#F1EFEA]">{ev.eventType}</span>
                  <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                  <span className={ev.side === 'Bullish' ? 'text-[#4ADEA8]' : 'text-[#F27979]'}>
                    {ev.side}
                  </span>
                </div>
                <p className="mt-1 text-xs text-[#9A958B]">{ev.note}</p>
              </div>
              <div className="shrink-0 font-mono text-xs tabular-nums text-left sm:text-right">
                <p className="text-[#ECE8DF]">{formatPrice(ev.price, decimals)}</p>
                <p className="text-[#7D786E]">{ev.size} lots</p>
              </div>
            </div>
          ))}
          {filteredTape.length === 0 && (
            <p className="px-5 py-8 text-center text-xs text-[#847F75]">
              No simulated events match this filter.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

export function OrderFlowPage() {
  return getRuntimeApiConfig().dataMode === 'mock' ? <MockOrderFlow /> : <LiveOrderFlow />;
}

const SEGMENT_OPTIONS: { value: TpoSegment; label: string }[] = [
  { value: 'new_york_rth', label: 'NY RTH' },
  { value: 'analytical_day', label: 'Analytical day' },
];

const LOCATION_LABELS: Record<string, string> = {
  inside_value_area: 'Inside value area',
  above_value_area_within_buffer: 'Above VAH (within buffer)',
  above_value_area_beyond_buffer: 'Above VAH (beyond buffer)',
  below_value_area_within_buffer: 'Below VAL (within buffer)',
  below_value_area_beyond_buffer: 'Below VAL (beyond buffer)',
};

function LiveOrderFlow() {
  const [symbol, setSymbol] = useState<IndexSymbol>('NAS100');
  const [segment, setSegment] = useState<TpoSegment>('new_york_rth');

  const orderFlow = useResource(
    `order-flow-summary:${symbol}`,
    (signal) => liveService.getOrderFlowSummary(symbol, { signal }),
    REFRESH_MS.tpo,
  );
  const tpo = useTpoProfile(symbol, segment);

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="CFD order flow unavailable · Quote-derived Time-at-Price Profile"
        title="Order Flow"
        subtitle={`${SYMBOL_MAP[symbol].label}. MT5 supplies quotes only, so trade-based order flow is not shown.`}
        action={<SegmentedControl options={SYMBOL_OPTIONS} value={symbol} onChange={setSymbol} ariaLabel="Order flow instrument" />}
      />

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Footprint, CVD, delta &amp; order-flow tape</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">Requires genuine trade-level data: traded volume and aggressor side.</p>
          </div>
          <DataBadge kind="unavailable" label="Unavailable for CFDs" />
        </div>
        <DataNotice>
          {orderFlow.data?.order_flow_note ??
            'MT5 supplies CFD quotes (bid/ask) only. Order flow and CVD require genuine trade-level data, which is not available for this instrument.'}{' '}
          TradePilot never derives volume or buyer/seller aggression from bid/ask quotes, so no footprint, CVD, absorption or big-order signals are shown.
        </DataNotice>
        {orderFlow.error && (
          <p className="text-xs text-[#F0B35A]" role="alert">Could not confirm with the backend: {orderFlow.error}</p>
        )}
      </section>

      <ProvenancePanel />

      <section className="surface-panel rounded-xl overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-[#22211E] px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-[#F1EFEA]">Quote-derived Time-at-Price Profile</h2>
              <DataBadge kind="quote-derived" />
            </div>
            <p className="mt-0.5 text-xs text-[#847F75]">
              30-minute periods at each price row, from sampled broker bid/ask midpoints. Not a volume profile.
            </p>
          </div>
          <SegmentedControl options={SEGMENT_OPTIONS} value={segment} onChange={setSegment} ariaLabel="Analytical session" />
        </div>
        <div className="p-5">
          <TpoBody state={tpo} />
        </div>
      </section>
    </div>
  );
}

function TpoBody({ state }: { state: ReturnType<typeof useTpoProfile> }) {
  const data: TpoResponse | null = state.data;

  if (state.error && !data) return <DataStatePanel kind="error" message={state.error} onRetry={state.refresh} />;
  if (state.loading && !data) return <DataStatePanel kind="loading" message="Loading the time-at-price profile." />;
  if (!data) return <DataStatePanel kind="empty" />;

  const session = data.analytical_session;
  const header = (
    <div className="grid grid-cols-1 gap-2 text-[11px] text-[#8F8A80] md:grid-cols-2">
      <p>
        <span className="text-[#B5B0A6]">Analytical session:</span> {session.label} · {session.session_date}
      </p>
      <p>
        <span className="text-[#B5B0A6]">Broker trading hours:</span> {data.broker_trading_availability.trading_hours}
        {data.broker_trading_availability.trade_mode ? ` · trade mode ${data.broker_trading_availability.trade_mode}` : ''}
      </p>
    </div>
  );

  if (data.status === 'unavailable' || !data.profile) {
    return (
      <div className="space-y-4">
        {header}
        <DataStatePanel kind="unavailable" title="Profile unavailable" message={data.reason} onRetry={state.refresh} />
      </div>
    );
  }

  const profile = data.profile;
  const digits = data.instrument_spec.digits;

  if (profile.status === 'no_data') {
    return (
      <div className="space-y-4">
        {header}
        <DataStatePanel
          kind="empty"
          title="No stored quotes for this session"
          message="The profile appears once the MT5 poller has stored quotes inside this session window."
          onRetry={state.refresh}
        />
      </div>
    );
  }

  const maxCount = Math.max(...profile.rows.map((r) => r.tpo_count), 1);

  return (
    <div className="space-y-5">
      {header}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="POC row" value={profile.poc ? `${formatQuotePrice(profile.poc.price_low, digits)}–${formatQuotePrice(profile.poc.price_high, digits)}` : '—'} />
        <Stat label="VAH (70%)" value={formatQuotePrice(profile.value_area?.vah ?? null, digits)} />
        <Stat label="VAL (70%)" value={formatQuotePrice(profile.value_area?.val ?? null, digits)} />
        <Stat
          label={profile.initial_balance?.complete === false ? 'Initial balance (partial)' : 'Initial balance'}
          value={profile.initial_balance ? `${formatQuotePrice(profile.initial_balance.low, digits)}–${formatQuotePrice(profile.initial_balance.high, digits)}` : '—'}
        />
        <Stat label="Last midpoint" value={formatQuotePrice(profile.last_mid, digits === null ? null : digits + 1)}
          note={profile.last_mid_location ? LOCATION_LABELS[profile.last_mid_location] ?? profile.last_mid_location : undefined} />
      </div>

      <div className="max-h-[480px] overflow-y-auto rounded-lg border border-[#22211E]">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 bg-[#11110F] text-[#7F7A70]">
            <tr>
              <th className="py-2 pl-4 pr-3 font-medium">Price row</th>
              <th className="py-2 px-3 font-medium">Time at price</th>
              <th className="py-2 px-3 text-right font-medium">TPOs</th>
              <th className="hidden py-2 pl-3 pr-4 font-medium sm:table-cell">Periods</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1A1917] font-mono tabular-nums">
            {profile.rows.map((row) => (
              <tr key={row.price_low} className={row.is_poc ? 'bg-[#221D12]' : row.in_value_area ? 'bg-[#151410]' : ''}>
                <td className={`py-1.5 pl-4 pr-3 ${row.is_poc ? 'text-[#E2C27E]' : 'text-[#D8D3C8]'}`}>
                  {formatQuotePrice(row.price_low, digits)}
                </td>
                <td className="py-1.5 px-3 w-1/2">
                  <div className="h-2 rounded-sm bg-[#1F1E1B]">
                    <div
                      className={`h-2 rounded-sm ${row.is_poc ? 'bg-[#E2C27E]' : row.in_value_area ? 'bg-[#8C7646]' : 'bg-[#4A4437]'}`}
                      style={{ width: `${(row.tpo_count / maxCount) * 100}%` }}
                    />
                  </div>
                </td>
                <td className="py-1.5 px-3 text-right text-[#B5B0A6]">{row.tpo_count}</td>
                <td className="hidden py-1.5 pl-3 pr-4 text-[#847F75] sm:table-cell">{row.periods}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="text-[11px] text-[#847F75]">
        Coverage: {profile.coverage.quotes_used.toLocaleString('en-US')} quotes in {profile.coverage.periods_with_quotes} of{' '}
        {profile.coverage.periods_in_session} periods
        {profile.coverage.largest_gap_seconds !== null ? ` · largest gap ${Math.round(profile.coverage.largest_gap_seconds)}s` : ''} · row size{' '}
        {profile.parameters.row_size} · tick {profile.parameters.tick_size}
      </p>
      <DataNotice>{data.notes.join(' ')}</DataNotice>
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-lg border border-[#22211E] bg-[#11110F] p-3">
      <p className="text-[11px] text-[#847F75]">{label}</p>
      <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-[#F1EFEA]">{value}</p>
      {note && <p className="mt-0.5 text-[11px] text-[#C9A65C]">{note}</p>}
    </div>
  );
}

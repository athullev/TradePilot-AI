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
import { SectionHeader, SegmentedControl } from '../components/ui/Primitives';

const SYMBOL_OPTIONS: { value: IndexSymbol; label: string }[] = [
  { value: 'NAS100', label: 'NAS100' },
  { value: 'US30', label: 'US30' },
];

export function OrderFlowPage() {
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

import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Check, Pause, Play } from 'lucide-react';
import { MOCK_STRATEGIES } from '../lib/api/mockData';
import type { NavPageId, StrategyItem } from '../types/trading';
import { DataBadge, DataNotice, DataStatePanel, SectionHeader } from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import { useStrategyCatalog } from '../lib/api/useBackendData';
import { AmtWorkspace } from '../components/platform/AmtWorkspace';

function MockStrategyCentre() {
  const [strategies, setStrategies] = useState<StrategyItem[]>(MOCK_STRATEGIES);
  const [selectedId, setSelectedId] = useState<string>(MOCK_STRATEGIES[0].id);

  const selected = strategies.find((s) => s.id === selectedId) ?? strategies[0];

  const toggleStatus = (id: string) => {
    setStrategies((prev) =>
      prev.map((s) =>
        s.id === id
          ? { ...s, status: s.status === 'Active' ? 'Paused' : 'Active' }
          : s,
      ),
    );
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Simulated Strategy Models · Prototype Rulesets"
        title="Strategy Centre"
        subtitle="Monitor playbook win rates, R-multiple expectancy, and rule activation status."
      />

      {/* Strategy Roster */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-3 xl:col-span-2">
          {strategies.map((strat) => {
            const isSelected = strat.id === selected.id;
            return (
              <article
                key={strat.id}
                className={`surface-panel rounded-xl p-5 transition-colors ${
                  isSelected ? 'border-[#544A32] bg-[#191815]' : 'hover:border-[#34322D]'
                }`}
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <button
                    type="button"
                    onClick={() => setSelectedId(strat.id)}
                    aria-pressed={isSelected}
                    className="min-w-0 flex-1 text-left cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-[#E2C27E] rounded-md"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span
                        className={`font-medium ${
                          strat.status === 'Active'
                            ? 'text-[#4ADEA8]'
                            : strat.status === 'Testing'
                              ? 'text-[#E2C27E]'
                              : 'text-[#8F8A80]'
                        }`}
                      >
                        {strat.status}
                      </span>
                      <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                      <span className="text-[#B5B0A6]">{strat.market}</span>
                      <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                      <span className="font-mono text-[#7D786E]">{strat.sessionWindow}</span>
                    </div>
                    <h2 className="mt-1.5 text-base font-semibold text-[#F1EFEA]">{strat.name}</h2>
                  </button>

                  <button
                    type="button"
                    onClick={() => toggleStatus(strat.id)}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 self-start rounded-md border border-[#2C2A24] bg-[#141412] px-3 py-1.5 text-xs font-medium text-[#D8D3C8] hover:border-[#4A4332] hover:text-[#E2C27E] cursor-pointer"
                  >
                    {strat.status === 'Active' ? (
                      <>
                        <Pause className="h-3.5 w-3.5" />
                        <span>Pause</span>
                      </>
                    ) : (
                      <>
                        <Play className="h-3.5 w-3.5" />
                        <span>Activate</span>
                      </>
                    )}
                  </button>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-4 border-t border-[#22211E] pt-3.5 text-xs sm:grid-cols-5">
                  <div>
                    <p className="text-[#78736A]">Win Rate</p>
                    <p className="mt-0.5 font-mono tabular-nums text-[#F1EFEA]">
                      {strat.winRate.toFixed(1)}%
                    </p>
                  </div>
                  <div>
                    <p className="text-[#78736A]">Profit Factor</p>
                    <p className="mt-0.5 font-mono tabular-nums text-[#E2C27E]">
                      {strat.profitFactor.toFixed(2)}
                    </p>
                  </div>
                  <div>
                    <p className="text-[#78736A]">Expectancy</p>
                    <p className="mt-0.5 font-mono tabular-nums text-[#4ADEA8]">
                      +{strat.expectancyR.toFixed(2)}R
                    </p>
                  </div>
                  <div>
                    <p className="text-[#78736A]">Net R</p>
                    <p className="mt-0.5 font-mono tabular-nums text-[#4ADEA8]">
                      +{strat.netR.toFixed(1)}R
                    </p>
                  </div>
                  <div>
                    <p className="text-[#78736A]">Sample</p>
                    <p className="mt-0.5 font-mono tabular-nums text-[#B5B0A6]">
                      {strat.totalTrades} trades
                    </p>
                  </div>
                </div>
              </article>
            );
          })}
        </div>

        {/* Selected Strategy Detail & Monthly R Chart */}
        <aside className="surface-panel rounded-xl p-5 flex flex-col gap-5 h-fit">
          <div>
            <p className="text-xs text-[#C9A65C]">Monthly Simulated Return (R)</p>
            <h3 className="mt-1 text-lg font-semibold text-[#F1EFEA]">{selected.name}</h3>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Avg hold {selected.avgHoldTime} · Max DD {selected.maxDrawdownPct.toFixed(1)}%
            </p>
          </div>

          <div className="h-[200px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={selected.monthlySeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#22211E" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="month"
                  axisLine={false}
                  tickLine={false}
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
                  formatter={(v: unknown) => [`${Number(v) >= 0 ? '+' : ''}${Number(v).toFixed(1)}R`, 'Return']}
                />
                <Bar dataKey="rMultiple" radius={[4, 4, 0, 0]}>
                  {selected.monthlySeries.map((entry) => (
                    <Cell
                      key={entry.month}
                      fill={entry.rMultiple >= 0 ? '#E2C27E' : '#D95E5E'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="border-t border-[#22211E] pt-4">
            <h4 className="text-xs font-semibold text-[#D8D3C8]">Execution Checklist</h4>
            <ul className="mt-3 space-y-2.5 text-xs leading-relaxed text-[#A29D93]">
              {selected.rules.map((rule, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#C9A65C]" />
                  <span>{rule}</span>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}

/** Optional entry to the Elliott Wave workspace (analysis only). */
function ElliottWaveEntry({ onNavigate }: { onNavigate?: (page: NavPageId) => void }) {
  if (!onNavigate) return null;
  return (
    <div className="surface-panel flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3">
      <div>
        <p className="text-sm font-medium text-[#F1EFEA]">Elliott Wave Intelligence</p>
        <p className="text-xs text-[#9A958B]">Universal MT5 scanner, Classic and Modern wave counts, trajectories and alerts. Analysis only.</p>
      </div>
      <button
        type="button"
        onClick={() => onNavigate('elliott-wave')}
        className="rounded-md border border-[#2C2A24] bg-[#191815] px-3 py-1.5 text-xs font-medium text-[#D8D4CC] hover:text-[#F1EFEA] cursor-pointer"
      >
        Open Elliott Wave
      </button>
    </div>
  );
}

export function StrategyCentrePage({ onNavigate }: { onNavigate?: (page: NavPageId) => void } = {}) {
  return (
    <div className="space-y-6">
      <ElliottWaveEntry onNavigate={onNavigate} />
      {getRuntimeApiConfig().dataMode === 'mock' ? <MockStrategyCentre /> : <LiveStrategyCentre />}
    </div>
  );
}

const INSTRUMENT_LABELS: Record<string, string> = {
  NASDAQ_CFD: 'NAS100 CFD (USTEC)',
  US30_CFD: 'US30 CFD',
  NQ: 'NQ futures',
  YM: 'YM futures',
};

function LiveStrategyCentre() {
  const { data, error, loading, refresh } = useStrategyCatalog();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const strategies = data?.strategies ?? [];
  const selected = strategies.find((s) => s.id === selectedId) ?? strategies[0];

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Strategy rules from the backend engine · No performance data"
        title="Strategy Centre"
        subtitle="The setups TradePilot evaluates, what each one needs, and where it can run today."
      />

      <AmtWorkspace />


      {error && !data ? (
        <DataStatePanel kind="error" message={error} onRetry={refresh} />
      ) : loading && !data ? (
        <DataStatePanel kind="loading" message="Loading the strategy catalog." />
      ) : strategies.length === 0 ? (
        <DataStatePanel kind="empty" title="No strategies returned" />
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
          <div className="space-y-3 xl:col-span-2">
            {strategies.map((strat) => {
              const isSelected = strat.id === selected?.id;
              const runnable = Object.values(strat.availability).some((a) => a.available);
              return (
                <article
                  key={strat.id}
                  className={`surface-panel rounded-xl p-5 transition-colors ${
                    isSelected ? 'border-[#544A32] bg-[#191815]' : 'hover:border-[#34322D]'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedId(strat.id)}
                    aria-pressed={isSelected}
                    className="w-full text-left cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-[#E2C27E] rounded-md"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {runnable ? (
                        <DataBadge kind="live" label="Can run" />
                      ) : (
                        <DataBadge kind="unavailable" label="Needs trade data" />
                      )}
                      <span className="text-[#B5B0A6]">{strat.required_data.join(' · ')}</span>
                    </div>
                    <h2 className="mt-1.5 text-base font-semibold text-[#F1EFEA]">{strat.name}</h2>
                    <p className="mt-1 text-xs text-[#9A958B]">{strat.description}</p>
                  </button>
                </article>
              );
            })}
            {data?.note && <DataNotice>{data.note}</DataNotice>}
          </div>

          {selected && (
            <aside className="surface-panel rounded-xl p-5 space-y-5 h-fit">
              <div>
                <p className="text-xs text-[#C9A65C]">Selected strategy</p>
                <h2 className="mt-1 text-lg font-semibold text-[#F1EFEA]">{selected.name}</h2>
              </div>

              <div>
                <h3 className="text-xs font-semibold text-[#D8D3C8]">Rules</h3>
                <ul className="mt-2 space-y-1.5 text-xs text-[#B5B0A6]">
                  {selected.rules.map((rule) => (
                    <li key={rule} className="flex gap-2">
                      <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#C9A65C]" />
                      <span>{rule}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div>
                <h3 className="text-xs font-semibold text-[#D8D3C8]">Availability</h3>
                <dl className="mt-2 space-y-2 text-xs">
                  {Object.entries(selected.availability).map(([instrument, availability]) => (
                    <div key={instrument}>
                      <dt className="flex items-center justify-between gap-2 text-[#B5B0A6]">
                        <span>{INSTRUMENT_LABELS[instrument] ?? instrument}</span>
                        <DataBadge kind={availability.available ? 'live' : 'unavailable'} label={availability.available ? 'Available' : 'Unavailable'} />
                      </dt>
                      {!availability.available && <dd className="mt-0.5 text-[11px] text-[#847F75]">{availability.reason}</dd>}
                    </div>
                  ))}
                </dl>
              </div>

              <div className="rounded-lg border border-dashed border-[#2C2A24] bg-[#11110F] p-4">
                <p className="text-xs font-medium text-[#D8D3C8]">No performance data</p>
                <p className="mt-1 text-[11px] leading-relaxed text-[#847F75]">{selected.performance_note}</p>
              </div>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}

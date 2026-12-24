import { useEffect, useMemo, useState } from 'react';
import { DataBadge, DataNotice, DataStatePanel } from '../ui/Primitives';
import { AmtSummary, ExecutionPanel, ProvenanceTable, SignalsTable, StrategyStatusList } from './PlatformPanels';
import { platformApi, useAmt, useSignals, useStrategySettings, useWatchlist } from '../../lib/api/platform';

function useWatchSymbol() {
  const watch = useWatchlist();
  const symbols = useMemo(() => (watch.data?.watchlist ?? []).map((w) => w.symbol), [watch.data]);
  const [symbol, setSymbol] = useState<string | null>(null);
  useEffect(() => {
    if (symbols.length && (!symbol || !symbols.includes(symbol))) setSymbol(symbols[0]);
  }, [symbols, symbol]);
  const picker = (
    <select aria-label="Instrument" value={symbol ?? ''} onChange={(e) => setSymbol(e.target.value)}
            className="rounded-md border border-[#272622] bg-[#11110F] px-2 py-1.5 text-xs text-[#E2C27E]">
      {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
    </select>
  );
  return { symbol, picker };
}

/** Strategy Centre (live): AMT state, strategy switches, execution and signal history. */
export function AmtWorkspace() {
  const { symbol, picker } = useWatchSymbol();
  const amt = useAmt(symbol);
  const signals = useSignals();
  const switches = useStrategySettings();
  const [error, setError] = useState<string | null>(null);

  const toggle = async (name: string, enabled: boolean) => {
    setError(null);
    try {
      await platformApi.setStrategyEnabled(name, enabled);
      switches.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-5">
      <section className="surface-panel rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Auction Market Theory: live state</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">Market Profile, value migration, acceptance and regime from broker data; strategy rules unchanged.</p>
          </div>
          {picker}
        </div>
        {amt.error && !amt.data ? <DataStatePanel kind="error" message={amt.error} onRetry={amt.refresh} compact />
          : !amt.data ? <DataStatePanel kind="loading" compact />
          : (
            <>
              <AmtSummary analysis={amt.data} />
              <StrategyStatusList analysis={amt.data} />
            </>
          )}
      </section>

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Strategy switches</h2>
        <div className="flex flex-wrap gap-3">
          {Object.entries(switches.data?.enabled ?? {}).map(([name, enabled]) => (
            <label key={name} className="flex items-center gap-2 rounded-md border border-[#272622] bg-[#11110F] px-3 py-1.5 text-xs text-[#D8D3C8]">
              <input type="checkbox" checked={enabled} onChange={(e) => toggle(name, e.target.checked)} />
              {name.replace(/_/g, ' ')}
            </label>
          ))}
        </div>
        {error && <p className="text-xs text-[#F0B35A]" role="alert">{error}</p>}
      </section>

      <ExecutionPanel />

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F1EFEA]">Signal history</h2>
          <span className="text-[11px] text-[#847F75]">{(signals.data?.lifecycle ?? []).join(' → ')}</span>
        </div>
        {signals.error && !signals.data ? <DataStatePanel kind="error" message={signals.error} onRetry={signals.refresh} compact />
          : !signals.data ? <DataStatePanel kind="loading" compact /> : <SignalsTable signals={signals.data.signals} />}
        {signals.data && <DataNotice>{signals.data.risk_template}</DataNotice>}
      </section>
    </div>
  );
}

/** Order Flow (live): per-metric provenance for any watchlist instrument. */
export function ProvenancePanel() {
  const { symbol, picker } = useWatchSymbol();
  const amt = useAmt(symbol);
  return (
    <section className="surface-panel rounded-xl p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-[#F1EFEA]">Data provenance by metric</h2>
          <p className="mt-0.5 text-xs text-[#847F75]">Source, method and availability of every AMT and order-flow metric.</p>
        </div>
        {picker}
      </div>
      {amt.error && !amt.data ? <DataStatePanel kind="error" message={amt.error} onRetry={amt.refresh} compact />
        : !amt.data ? <DataStatePanel kind="loading" compact />
        : (
          <>
            <p className="text-xs text-[#B5B0A6]">
              Genuine executed-trade data for {symbol}:{' '}
              {amt.data.order_flow?.genuine_trade_data
                ? <DataBadge kind="live" label="available" />
                : <DataBadge kind="unavailable" label={`unavailable (${amt.data.order_flow?.trade_ticks_last_hour ?? 0} trade ticks in the last hour)`} />}
            </p>
            <ProvenanceTable analysis={amt.data} />
          </>
        )}
    </section>
  );
}

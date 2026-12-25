import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { DataBadge, DataNotice, DataStatePanel, SectionHeader } from '../components/ui/Primitives';
import { Stat } from '../components/platform/PlatformPanels';
import { getRuntimeApiConfig } from '../lib/api/config';
import { fmtMoney, useAnalytics } from '../lib/api/platform';

export function AnalyticsPage() {
  const { data, error, loading, refresh } = useAnalytics();

  if (getRuntimeApiConfig().dataMode === 'mock') {
    return (
      <div className="space-y-6">
        <SectionHeader meta="Genuine account history only" title="Analytics" subtitle="Performance from real MT5 deals." />
        <DataStatePanel kind="unavailable" title="Not available in mock mode"
          message="Analytics are computed only from genuine MT5 account deals and are never simulated. Switch to Live in Settings." />
      </div>
    );
  }

  const m = data?.metrics;
  return (
    <div className="space-y-6">
      <SectionHeader
        meta="MT5 history_deals_get · genuine account deals only"
        title="Analytics"
        subtitle="Win rate, profit factor, R-multiples and drawdown from the connected account's closed trades. No sample data."
        action={<DataBadge kind="live" label="Account history" />}
      />
      {error && !data ? <DataStatePanel kind="error" message={error} onRetry={refresh} />
        : loading && !data ? <DataStatePanel kind="loading" message="Reading account deal history." />
        : !data ? null
        : data.status !== 'success' ? <DataStatePanel kind="unavailable" message={data.message} onRetry={refresh} />
        : !m ? (
          <DataStatePanel kind="empty" title="No closed trades yet"
            message={`${data.message ?? 'No closed trades.'} Metrics appear after the first closed trade; nothing is estimated or simulated.`} />
        ) : (
          <>
            <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Net result" value={fmtMoney(m.net_profit)} tone={m.net_profit >= 0 ? 'up' : 'down'} note={`${data.trade_count} closed trades`} />
              <Stat label="Win rate" value={`${m.win_rate_percent}%`} note="Historical; not a probability of future profit" />
              <Stat label="Profit factor" value={m.profit_factor ?? '—'} note={`avg win ${fmtMoney(m.average_win)} · avg loss ${fmtMoney(m.average_loss)}`} />
              <Stat label="Average R" value={m.average_r_multiple ?? '—'} note={`${m.r_multiple_trades} TradePilot trades with a known stop`} />
              <Stat label="Max drawdown (closed trades)" value={fmtMoney(m.max_drawdown_closed_trades)} />
            </section>
            {[['Daily results', data.daily ?? []], ['Monthly results', data.monthly ?? []]].map(([title, rows]) => (
              <section key={title as string} className="surface-panel rounded-xl p-5">
                <h2 className="mb-3 text-sm font-semibold text-[#F1EFEA]">{title as string}</h2>
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={rows as { period: string; profit: number }[]}>
                      <CartesianGrid stroke="#1E1D1A" vertical={false} />
                      <XAxis dataKey="period" tick={{ fill: '#847F75', fontSize: 10 }} />
                      <YAxis tick={{ fill: '#847F75', fontSize: 10 }} />
                      <Tooltip contentStyle={{ background: '#141412', border: '1px solid #2C2A24', fontSize: 12 }} />
                      <Bar dataKey="profit">
                        {(rows as { profit: number }[]).map((r, i) => <Cell key={i} fill={r.profit >= 0 ? '#35B889' : '#D95E5E'} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            ))}
            <section className="surface-panel rounded-xl p-5">
              <h2 className="mb-3 text-sm font-semibold text-[#F1EFEA]">By strategy / source</h2>
              <table className="w-full text-xs">
                <thead className="text-[#7F7A70]"><tr><th className="py-1 text-left">Strategy</th><th className="text-right">Trades</th><th className="text-right">Win rate</th><th className="text-right">Net</th></tr></thead>
                <tbody>{(data.by_strategy ?? []).map((s) => (
                  <tr key={s.strategy} className="font-mono"><td className="py-1 font-sans">{s.strategy.replace(/_/g, ' ')}</td>
                    <td className="text-right">{s.trades}</td><td className="text-right">{s.win_rate_percent}%</td>
                    <td className={`text-right ${s.net_profit >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{fmtMoney(s.net_profit)}</td></tr>
                ))}</tbody>
              </table>
            </section>
          </>
        )}
      <DataNotice>
        Source: {data?.source ?? 'MT5 account deals'}. R-multiples need the trade's initial stop, so they are shown only for TradePilot orders.
        Past results do not predict future results.
      </DataNotice>
    </div>
  );
}

import { DataBadge, DataNotice, DataStatePanel, SectionHeader } from '../components/ui/Primitives';
import { AccountPanel, ExecutionPanel, OrdersTable, PositionsTable } from '../components/platform/PlatformPanels';
import { getRuntimeApiConfig } from '../lib/api/config';
import { fmtMoney, fmtTime, useAnalytics, useOrders, usePositions } from '../lib/api/platform';

export function TradeMonitorPage() {
  const positions = usePositions();
  const orders = useOrders();
  const analytics = useAnalytics();

  if (getRuntimeApiConfig().dataMode === 'mock') {
    return (
      <div className="space-y-6">
        <SectionHeader meta="Live MT5 account only" title="Trade Monitor" subtitle="Open positions, TradePilot orders and closed trades." />
        <DataStatePanel kind="unavailable" title="Not available in mock mode"
          message="The Trade Monitor shows only genuine MT5 account data. Switch to Live in Settings." />
      </div>
    );
  }

  const closed = [...(analytics.data?.trades ?? [])].reverse().slice(0, 50);

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Live MT5 account · positions_get / history_deals_get"
        title="Trade Monitor"
        subtitle="Open positions (TradePilot and manual), TradePilot demo orders, and closed trades from the account history."
        action={<DataBadge kind="live" label="Live MT5" />}
      />
      <AccountPanel />
      <ExecutionPanel />

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Open positions</h2>
        {positions.error && !positions.data ? <DataStatePanel kind="error" message={positions.error} onRetry={positions.refresh} compact />
          : !positions.data ? <DataStatePanel kind="loading" compact /> : <PositionsTable positions={positions.data.positions} />}
      </section>

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">TradePilot orders</h2>
        {orders.error && !orders.data ? <DataStatePanel kind="error" message={orders.error} onRetry={orders.refresh} compact />
          : !orders.data ? <DataStatePanel kind="loading" compact /> : <OrdersTable orders={orders.data.orders} />}
      </section>

      <section className="surface-panel rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Closed trades (account history)</h2>
        {analytics.error && !analytics.data ? <DataStatePanel kind="error" message={analytics.error} onRetry={analytics.refresh} compact />
          : !analytics.data ? <DataStatePanel kind="loading" compact />
          : closed.length === 0 ? <DataStatePanel kind="empty" title="No closed trades" message={analytics.data.message ?? 'No closed trades in the period.'} compact />
          : (
            <div className="overflow-x-auto rounded-lg border border-[#22211E]">
              <table className="w-full text-xs">
                <thead className="bg-[#11110F] text-[#7F7A70]"><tr>
                  <th className="py-2 px-3 text-left">Closed</th><th className="py-2 px-3 text-left">Symbol</th><th className="py-2 px-3 text-left">Side</th>
                  <th className="py-2 px-3 text-right">Entry</th><th className="py-2 px-3 text-right">Exit</th><th className="py-2 px-3 text-left">Reason</th>
                  <th className="py-2 px-3 text-right">R</th><th className="py-2 px-3 text-right">Result</th><th className="py-2 px-3 text-left">Source</th></tr></thead>
                <tbody className="divide-y divide-[#1A1917] font-mono">
                  {closed.map((t) => (
                    <tr key={t.position_id}>
                      <td className="py-2 px-3 text-[#847F75]">{fmtTime(t.closed_at).slice(0, 16)}</td>
                      <td className="py-2 px-3 text-[#E2C27E]">{t.symbol}</td>
                      <td className="py-2 px-3">{t.direction.toUpperCase()}</td>
                      <td className="py-2 px-3 text-right">{t.entry_price}</td>
                      <td className="py-2 px-3 text-right">{t.exit_price}</td>
                      <td className="py-2 px-3 font-sans text-[#9A958B]">{t.close_reason.replace(/_/g, ' ')}</td>
                      <td className="py-2 px-3 text-right">{t.r_multiple ?? '—'}</td>
                      <td className={`py-2 px-3 text-right ${t.profit >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{fmtMoney(t.profit)}</td>
                      <td className="py-2 px-3 font-sans text-[#847F75]">{t.source === 'tradepilot' ? 'TradePilot' : 'Manual / other'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </section>
      <DataNotice>
        Orders are only ever sent in DEMO_AUTO mode to a positively verified demo account. Every TradePilot position carries a
        protective stop loss; a missing stop raises a critical notification and is restored automatically in DEMO_AUTO.
      </DataNotice>
    </div>
  );
}

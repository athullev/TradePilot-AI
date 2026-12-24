import { useState, type FormEvent } from 'react';
import { Bell, Plus, Trash2 } from 'lucide-react';
import type { IndexSymbol, TradingAlert } from '../types/trading';
import { formatPrice } from '../utils/tradingMath';
import { DataBadge, DataNotice, DataStatePanel, SectionHeader } from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import { toStrategyAlert } from '../lib/api/mappers';
import { useStrategyAlerts } from '../lib/api/useBackendData';
import { NotificationList } from '../components/platform/PlatformPanels';

interface AlertsPageProps {
  alerts: TradingAlert[];
  onAddAlert: (alert: TradingAlert) => void;
  onToggleAlert: (id: string) => void;
  onDeleteAlert: (id: string) => void;
}

const CONDITIONS: TradingAlert['conditionType'][] = [
  'Price Above',
  'Price Below',
  'CVD Threshold',
  'Session High Break',
  'Delta Divergence',
];

export function AlertsPage({
  alerts,
  onAddAlert,
  onToggleAlert,
  onDeleteAlert,
}: AlertsPageProps) {
  const [symbol, setSymbol] = useState<IndexSymbol>('NAS100');
  const [conditionType, setConditionType] = useState<TradingAlert['conditionType']>('Price Above');
  const [threshold, setThreshold] = useState('21500');
  const [channel, setChannel] = useState<TradingAlert['channel']>('In-App');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const numeric = Number(threshold);
    if (!Number.isFinite(numeric) || (conditionType !== 'Delta Divergence' && numeric <= 0)) {
      setError('Enter a valid positive threshold value.');
      return;
    }
    setError('');
    onAddAlert({
      id: `AL-${Math.floor(1000 + Math.random() * 9000)}`,
      symbol,
      conditionType,
      threshold: numeric,
      note: note.trim() || `${conditionType} trigger on ${symbol}`,
      active: true,
      createdAt: 'Just now',
      channel,
    });
    setNote('');
  };

  const activeCount = alerts.filter((a) => a.active).length;
  const mockMode = getRuntimeApiConfig().dataMode === 'mock';

  return (
    <div className="space-y-6">
      <SectionHeader
        meta={mockMode ? 'Simulated Alert Rules · Local Session State' : 'Backend strategy alerts · Local rules stay in this browser'}
        title="Alerts"
        subtitle={
          mockMode
            ? 'Configure price and order-flow alert thresholds ahead of FastAPI webhook integration.'
            : 'Strategy alerts recorded by the TradePilot backend, plus personal alert rules saved only in this browser.'
        }
      />

      {!mockMode && (
        <section className="surface-panel rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Notification history (real time)</h2>
            <span className="text-[11px] text-[#847F75]">Signals, orders, SL/TP, closures, connection, data-feed and risk-limit events</span>
          </div>
          <NotificationList />
        </section>
      )}

      {!mockMode && <StrategyAlertsPanel />}

      {!mockMode && (
        <DataNotice>
          Local alert rules below are saved in this browser only. They are not sent to the backend and nothing monitors
          or triggers them yet. CVD and delta conditions cannot be evaluated for CFDs (no genuine trade data).
        </DataNotice>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        {/* Alert List */}
        <section className="surface-panel rounded-xl overflow-hidden xl:col-span-2">
          <div className="flex items-center justify-between border-b border-[#22211E] px-5 py-4">
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Configured Alerts</h2>
            <span className="font-mono text-xs text-[#C9A65C]">{activeCount} active</span>
          </div>

          <div className="divide-y divide-[#1F1E1B]">
            {alerts.map((alert) => (
              <div
                key={alert.id}
                className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-semibold text-[#F1EFEA]">{alert.symbol}</span>
                    <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                    <span className="text-[#C9A65C]">{alert.conditionType}</span>
                    <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                    <span className="font-mono tabular-nums text-[#ECE8DF]">
                      {alert.conditionType === 'CVD Threshold'
                        ? alert.threshold.toLocaleString('en-US')
                        : formatPrice(alert.threshold, alert.symbol === 'US30' ? 0 : 2)}
                    </span>
                    <span aria-hidden="true" className="text-[#4D4A43]">·</span>
                    <span className="text-[#7D786E]">{alert.channel}</span>
                  </div>
                  <p className="mt-1 text-xs text-[#9A958B]">{alert.note}</p>
                  <p className="mt-1 font-mono text-[11px] text-[#706B62]">
                    {alert.triggeredAt ? `Triggered ${alert.triggeredAt}` : `Created ${alert.createdAt}`}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => onToggleAlert(alert.id)}
                    className={`rounded-md border px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                      alert.active
                        ? 'border-[#2E5544] bg-[#162920] text-[#4ADEA8]'
                        : 'border-[#2B2A25] bg-[#191815] text-[#8F8A80]'
                    }`}
                  >
                    {alert.active ? 'Active' : 'Paused'}
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteAlert(alert.id)}
                    aria-label={`Delete alert for ${alert.symbol}`}
                    className="flex h-8 w-8 items-center justify-center rounded-md border border-[#2B2A25] bg-[#191815] text-[#8F8A80] hover:border-[#4E2A2A] hover:text-[#F27979] cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
            {alerts.length === 0 && (
              <div className="flex flex-col items-center gap-2 py-12 text-center">
                <Bell className="h-5 w-5 text-[#6E6A61]" />
                <p className="text-sm text-[#9A958B]">No alerts configured yet.</p>
                <p className="text-xs text-[#706B62]">Use the form to add a NASDAQ or US30 trigger.</p>
              </div>
            )}
          </div>
        </section>

        {/* Create Alert Form */}
        <form onSubmit={handleSubmit} className="surface-panel rounded-xl p-5 space-y-4 h-fit">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Create Alert</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">Stored locally until FastAPI webhook sync is enabled.</p>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="alert-symbol" className="block text-xs text-[#9A958B]">
              Symbol
            </label>
            <select
              id="alert-symbol"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value as IndexSymbol)}
              className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
            >
              <option value="NAS100">NAS100 (NASDAQ 100)</option>
              <option value="US30">US30 (Dow Jones 30)</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="alert-condition" className="block text-xs text-[#9A958B]">
              Condition
            </label>
            <select
              id="alert-condition"
              value={conditionType}
              onChange={(e) => setConditionType(e.target.value as TradingAlert['conditionType'])}
              className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
            >
              {CONDITIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="alert-threshold" className="block text-xs text-[#9A958B]">
              Threshold Level
            </label>
            <input
              id="alert-threshold"
              type="number"
              step="any"
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="alert-channel" className="block text-xs text-[#9A958B]">
              Delivery Channel
            </label>
            <select
              id="alert-channel"
              value={channel}
              onChange={(e) => setChannel(e.target.value as TradingAlert['channel'])}
              className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
            >
              <option value="In-App">In-App</option>
              <option value="Webhook">Webhook (FastAPI)</option>
              <option value="Desktop">Desktop</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="alert-note" className="block text-xs text-[#9A958B]">
              Note (optional)
            </label>
            <input
              id="alert-note"
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g., Check CVD confirmation on break"
              className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] placeholder:text-[#66625A] focus:border-[#C9A65C] focus:outline-none"
            />
          </div>

          {error && (
            <p className="text-xs text-[#F27979]" role="alert">
              {error}
            </p>
          )}

          <button
            type="submit"
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[#E2C27E] px-4 py-2 text-xs font-semibold text-[#11100C] hover:bg-[#ECD195] transition-colors cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Alert</span>
          </button>
        </form>
      </div>
    </div>
  );
}

function StrategyAlertsPanel() {
  const { data, error, loading, refresh } = useStrategyAlerts();
  const alerts = (data?.alerts ?? []).map(toStrategyAlert);

  return (
    <section className="surface-panel rounded-xl overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#22211E] px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold text-[#F1EFEA]">Strategy Alerts</h2>
          <p className="mt-0.5 text-xs text-[#847F75]">
            Recorded by the backend when a strategy, its confirmations and risk checks all pass. Read-only here.
          </p>
        </div>
        <DataBadge kind="live" label="Backend" />
      </div>

      <div className="p-5">
        {error && !data ? (
          <DataStatePanel kind="error" message={error} onRetry={refresh} compact />
        ) : loading && !data ? (
          <DataStatePanel kind="loading" compact />
        ) : alerts.length === 0 ? (
          <DataStatePanel
            kind="empty"
            title="No strategy alerts"
            message="Strategies need genuine trade data, which MT5 CFD quotes do not provide, so alerts appear only when trades are supplied to the backend."
            compact
          />
        ) : (
          <div className="divide-y divide-[#1F1E1B]">
            {alerts.map((alert) => (
              <div key={alert.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-semibold text-[#F1EFEA]">{alert.strategy}</span>
                    <span className="font-mono text-[#C9A65C]">{alert.symbol ?? alert.backendSymbol}</span>
                    {alert.direction && (
                      <span className={alert.direction === 'bullish' ? 'text-[#4ADEA8]' : 'text-[#F27979]'}>
                        {alert.direction}
                      </span>
                    )}
                    {alert.isTestAlert && <DataBadge kind="simulated" label="Test alert" />}
                  </div>
                  <p className="mt-1 truncate text-xs text-[#9A958B]">{alert.message || '—'}</p>
                </div>
                <div className="flex shrink-0 items-center gap-3 text-[11px] text-[#847F75]">
                  {alert.score !== null && (
                    <span title="Confirmation score: setup quality, not a probability of profit.">
                      Confirmation {alert.score}
                      {alert.setupQuality ? ` · ${alert.setupQuality}` : ''}
                    </span>
                  )}
                  <span>{alert.acknowledged ? 'Acknowledged' : alert.status}</span>
                  <span className="font-mono">{alert.createdAt.replace('T', ' ').slice(0, 16)} UTC</span>
                </div>
              </div>
            ))}
          </div>
        )}
        {error && data && <p className="mt-3 text-xs text-[#F0B35A]" role="alert">Refresh failed: {error}</p>}
      </div>
    </section>
  );
}

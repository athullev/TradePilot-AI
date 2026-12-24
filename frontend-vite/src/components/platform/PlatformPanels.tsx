import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Bell, Search, ShieldOff, Star, Trash2, X } from 'lucide-react';
import { DataBadge, DataNotice, DataStatePanel } from '../ui/Primitives';
import {
  fmtMoney,
  fmtPrice,
  fmtTime,
  platformApi,
  useAccountSummary,
  useExecutionStatus,
  useWatchlist,
  type AmtAnalysis,
  type InstrumentSearch,
  type LivePosition,
  type OrderRecord,
  type Signal,
  type WatchQuote,
} from '../../lib/api/platform';
import { notificationStore, requestBrowserNotifications, useNotifications } from '../../lib/api/notifications';
import { resourceStore } from '../../lib/api/resourceStore';
import { getRuntimeApiConfig } from '../../lib/api/config';

const panel = 'surface-panel rounded-xl';
const th = 'py-2 px-3 font-medium text-left';
const td = 'py-2 px-3';

/** Refresh every subscribed resource (cheap: only active subscriptions poll). */
function refreshAll(_prefix: string) {
  resourceStore.refreshAll();
}

export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: 'up' | 'down' }) {
  return (
    <div className={`${panel} p-4`}>
      <p className="text-xs text-[#847F75]">{label}</p>
      <p className={`mt-1 font-mono text-lg font-semibold tabular-nums ${tone === 'up' ? 'text-[#4ADEA8]' : tone === 'down' ? 'text-[#F27979]' : 'text-[#F1EFEA]'}`}>
        {value}
      </p>
      {note && <div className="mt-1 text-[11px] text-[#78736A]">{note}</div>}
    </div>
  );
}

function ActionError({ error }: { error: string | null }) {
  return error ? <p className="mt-2 text-xs text-[#F0B35A]" role="alert">{error}</p> : null;
}

// ---------------- account ----------------

export function AccountPanel() {
  const { data, error, loading, refresh } = useAccountSummary();
  if (error && !data) return <DataStatePanel kind="error" message={error} onRetry={refresh} />;
  if (loading && !data) return <DataStatePanel kind="loading" message="Reading the MT5 account." />;
  if (!data) return null;
  const a = data.account;
  if (a.status !== 'connected') {
    return <DataStatePanel kind="unavailable" title="MT5 account unavailable" message={a.message ?? 'Not connected.'} onRetry={refresh} />;
  }
  const typeBadge =
    a.account_type === 'demo' && a.verification.verified_demo ? (
      <DataBadge kind="live" label="Verified DEMO account" />
    ) : a.account_type === 'real' ? (
      <DataBadge kind="unavailable" label="REAL account: automated trading refused" />
    ) : (
      <DataBadge kind="stale" label={`Account not verified (${a.account_type})`} />
    );
  const daily = data.daily_pnl;
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-[#B5B0A6]">
        {typeBadge}
        <span className="font-mono">{a.server}</span>
        <span aria-hidden="true" className="text-[#4D4A43]">·</span>
        <span>{a.company}</span>
        <span aria-hidden="true" className="text-[#4D4A43]">·</span>
        <span className="font-mono">{a.login_masked}</span>
        <span aria-hidden="true" className="text-[#4D4A43]">·</span>
        <span>{a.currency} · 1:{a.leverage}</span>
        <DataBadge kind={data.execution_mode.effective === 'DEMO_AUTO' ? 'live' : 'quote-derived'}
                   label={data.execution_mode.effective === 'DEMO_AUTO' ? 'DEMO_AUTO: automated demo orders' : 'SIGNAL_ONLY: no orders'} />
        {!a.trading_permissions?.terminal_algo_trading_enabled && (
          <DataBadge kind="unavailable" label="Algo Trading off in MT5" />
        )}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Balance" value={fmtMoney(a.balance, a.currency)} />
        <Stat label="Equity" value={fmtMoney(a.equity, a.currency)} />
        <Stat label="Floating P/L" value={fmtMoney(a.floating_profit, a.currency)}
              tone={(a.floating_profit ?? 0) > 0 ? 'up' : (a.floating_profit ?? 0) < 0 ? 'down' : undefined} />
        <Stat label="Daily P/L (since 00:00 UTC)" value={fmtMoney(daily?.total, a.currency)}
              tone={(daily?.total ?? 0) > 0 ? 'up' : (daily?.total ?? 0) < 0 ? 'down' : undefined}
              note={daily ? `closed ${fmtMoney(daily.closed, a.currency)}` : 'unavailable'} />
        <Stat label="Margin used / free" value={`${fmtMoney(a.margin, a.currency)}`} note={`free ${fmtMoney(a.margin_free, a.currency)}`} />
        <Stat label="Open positions" value={data.open_positions ?? '—'}
              note={a.margin_level ? `margin level ${a.margin_level.toFixed(0)}%` : 'no margin in use'} />
      </div>
    </section>
  );
}

// ---------------- execution / kill switch ----------------

export function ExecutionPanel() {
  const { data, error, refresh } = useExecutionStatus();
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  if (error && !data) return <DataStatePanel kind="error" message={error} onRetry={refresh} compact />;
  if (!data) return <DataStatePanel kind="loading" compact />;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
      refresh();
      refreshAll('platform:');
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={`${panel} p-5 space-y-3`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-[#F1EFEA]">Execution engine</h2>
          <p className="mt-0.5 text-xs text-[#847F75]">
            Mode is set when the backend starts (TRADEPILOT_EXECUTION_MODE). LIVE_AUTO is not available in this build.
          </p>
        </div>
        <DataBadge kind={data.mode.effective === 'DEMO_AUTO' ? 'live' : 'quote-derived'} label={data.mode.effective} />
      </div>
      {data.mode.message && <DataNotice>{data.mode.message}</DataNotice>}
      <ul className="grid grid-cols-1 gap-1 text-xs text-[#B5B0A6] sm:grid-cols-2">
        <li>Account verified demo: <b className={data.account_verified_demo ? 'text-[#4ADEA8]' : 'text-[#F27979]'}>{data.account_verified_demo ? 'yes' : 'no'}</b></li>
        <li>MT5 Algo Trading: <b className={data.algo_trading_enabled ? 'text-[#4ADEA8]' : 'text-[#F27979]'}>{data.algo_trading_enabled ? 'enabled' : 'disabled'}</b></li>
        <li>Risk per trade: <b>{String(data.risk_settings.risk_per_trade_percent)}%</b> · daily loss limit {String(data.risk_settings.max_daily_loss_percent)}%</li>
        <li>Max positions: {String(data.risk_settings.max_open_positions)} · per symbol {String(data.risk_settings.max_positions_per_symbol)}</li>
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        {data.kill_switch.active ? (
          <>
            <span className="rounded-md border border-[#5C2A2A] bg-[#2A1414] px-2.5 py-1 text-xs font-semibold text-[#F27979]">
              KILL SWITCH ACTIVE: {data.kill_switch.reason}
            </span>
            <button type="button" disabled={busy} onClick={() => act(() => platformApi.releaseKillSwitch('Released from dashboard.'))}
                    className="rounded-md border border-[#3A3630] px-3 py-1.5 text-xs text-[#D8D3C8] hover:border-[#544A32] cursor-pointer disabled:opacity-50">
              Release kill switch
            </button>
          </>
        ) : (
          <button type="button" disabled={busy} onClick={() => act(() => platformApi.activateKillSwitch('Activated from dashboard.'))}
                  className="inline-flex items-center gap-2 rounded-md border border-[#7A2E2E] bg-[#3A1515] px-3 py-1.5 text-xs font-semibold text-[#F8B4B4] hover:bg-[#4A1A1A] cursor-pointer disabled:opacity-50">
            <ShieldOff className="h-3.5 w-3.5" /> Emergency kill switch
          </button>
        )}
      </div>
      <ActionError error={actionError} />
    </section>
  );
}

// ---------------- watchlist + discovery ----------------

function quoteBadge(q: WatchQuote) {
  if (q.status === 'fresh') return <DataBadge kind="live" label="Live MT5" />;
  if (q.status === 'stale') return <DataBadge kind="stale" label={`Stale ${Math.round(q.age_seconds ?? 0)}s`} />;
  return <DataBadge kind="unavailable" label={q.status.replace(/_/g, ' ')} />;
}

export function WatchlistTable({ selected, onSelect }: { selected: string | null; onSelect: (s: string) => void }) {
  const { data, error, loading, refresh } = useWatchlist();
  const [actionError, setActionError] = useState<string | null>(null);
  if (error && !data) return <DataStatePanel kind="error" message={error} onRetry={refresh} />;
  if (loading && !data) return <DataStatePanel kind="loading" message="Loading watchlist quotes." />;
  if (!data) return null;
  const fav = new Map(data.watchlist.map((w) => [w.symbol, w.favourite]));
  const quotes = [...data.quotes].sort((a, b) => Number(fav.get(b.symbol)) - Number(fav.get(a.symbol)));

  const act = async (fn: () => Promise<unknown>) => {
    setActionError(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section className={`${panel} overflow-hidden`}>
      <div className="flex items-center justify-between border-b border-[#22211E] px-5 py-3">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Watchlist (streamed)</h2>
        <span className="text-[11px] text-[#847F75]">Only watchlist instruments are streamed · 2 s refresh</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-xs">
          <thead className="bg-[#11110F] text-[#7F7A70]">
            <tr>
              <th className={th}></th><th className={th}>Instrument</th><th className={`${th} text-right`}>Bid</th>
              <th className={`${th} text-right`}>Ask</th><th className={`${th} text-right`}>Spread</th>
              <th className={`${th} text-right`}>Change vs prior daily close</th><th className={th}>Status</th>
              <th className={th}>Tradable</th><th className={th}></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1A1917] font-mono tabular-nums">
            {quotes.map((q) => (
              <tr key={q.symbol} onClick={() => onSelect(q.symbol)}
                  className={`cursor-pointer ${selected === q.symbol ? 'bg-[#1D1B16]' : 'hover:bg-[#151412]'}`}>
                <td className={td}>
                  <button type="button" aria-label={fav.get(q.symbol) ? 'Remove favourite' : 'Add favourite'}
                          onClick={(e) => { e.stopPropagation(); void act(() => platformApi.setFavourite(q.symbol, !fav.get(q.symbol))); }}
                          className="cursor-pointer">
                    <Star className={`h-3.5 w-3.5 ${fav.get(q.symbol) ? 'fill-[#E2C27E] text-[#E2C27E]' : 'text-[#5E5A52]'}`} />
                  </button>
                </td>
                <td className={`${td} font-sans font-semibold text-[#E2C27E]`}>{q.symbol}</td>
                <td className={`${td} text-right text-[#F1EFEA]`}>{fmtPrice(q.bid, q.digits)}</td>
                <td className={`${td} text-right text-[#F1EFEA]`}>{fmtPrice(q.ask, q.digits)}</td>
                <td className={`${td} text-right text-[#B5B0A6]`}>{q.spread_points ?? '—'} pts</td>
                <td className={`${td} text-right ${(q.change ?? 0) >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>
                  {q.change_percent === null || q.change_percent === undefined ? '—' : `${q.change_percent > 0 ? '+' : ''}${q.change_percent.toFixed(2)}%`}
                </td>
                <td className={td}>{quoteBadge(q)}</td>
                <td className={`${td} font-sans`}>{q.tradable ? <span className="text-[#4ADEA8]">yes</span> : <span className="text-[#847F75]">{q.trade_mode ?? '—'}</span>}</td>
                <td className={td}>
                  <button type="button" aria-label={`Remove ${q.symbol}`} className="cursor-pointer text-[#5E5A52] hover:text-[#F27979]"
                          onClick={(e) => { e.stopPropagation(); void act(() => platformApi.removeFromWatchlist(q.symbol)); }}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="px-5 pb-3"><ActionError error={actionError} /></div>
    </section>
  );
}

export function InstrumentSearchPanel({ onAdded }: { onAdded?: () => void }) {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<string | null>(null);
  const [tradableOnly, setTradableOnly] = useState(false);
  const [result, setResult] = useState<InstrumentSearch | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const handle = setTimeout(() => {
      platformApi.searchInstruments(query, category, tradableOnly, controller.signal)
        .then((r) => { setResult(r); setError(null); })
        .catch((e) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : String(e)); });
    }, 250);
    return () => { clearTimeout(handle); controller.abort(); };
  }, [query, category, tradableOnly]);

  const add = async (symbol: string) => {
    try {
      await platformApi.addToWatchlist(symbol);
      setResult((r) => r && { ...r, instruments: r.instruments.map((i) => (i.symbol === symbol ? { ...i, in_watchlist: true } : i)) });
      onAdded?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section className={`${panel} p-5 space-y-3`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Discover instruments</h2>
        <span className="text-[11px] text-[#847F75]">{result ? `${result.total_discovered.toLocaleString('en-US')} discovered from MT5` : '…'}</span>
      </div>
      <div className="flex flex-wrap gap-2">
        <label className="relative flex-1 min-w-[180px]">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#5E5A52]" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Symbol or description"
                 className="w-full rounded-md border border-[#272622] bg-[#11110F] py-1.5 pl-8 pr-2 text-xs text-[#F1EFEA] outline-none focus:border-[#544A32]" />
        </label>
        <select value={category ?? ''} onChange={(e) => setCategory(e.target.value || null)} aria-label="Category"
                className="rounded-md border border-[#272622] bg-[#11110F] px-2 text-xs text-[#D8D3C8]">
          <option value="">All categories</option>
          {result && Object.entries(result.categories).map(([name, c]) => (
            <option key={name} value={name}>{name} ({c.count.toLocaleString('en-US')}, {c.tradable.toLocaleString('en-US')} tradable)</option>
          ))}
        </select>
        <label className="flex items-center gap-1.5 text-xs text-[#B5B0A6]">
          <input type="checkbox" checked={tradableOnly} onChange={(e) => setTradableOnly(e.target.checked)} /> Tradable only
        </label>
      </div>
      {error && <p className="text-xs text-[#F0B35A]" role="alert">{error}</p>}
      <div className="max-h-[320px] overflow-y-auto rounded-lg border border-[#22211E]">
        <table className="w-full text-xs">
          <tbody className="divide-y divide-[#1A1917]">
            {result?.instruments.map((i) => (
              <tr key={i.symbol}>
                <td className={`${td} font-mono font-semibold text-[#E2C27E]`}>{i.symbol}</td>
                <td className={`${td} text-[#9A958B] truncate max-w-[220px]`}>{i.description}</td>
                <td className={`${td} text-[#847F75]`}>{i.category}</td>
                <td className={td}>{i.tradable ? <span className="text-[#4ADEA8]">tradable</span> : <span className="text-[#847F75]">{i.trade_mode}</span>}</td>
                <td className={`${td} text-right`}>
                  {i.in_watchlist ? <span className="text-[#847F75]">in watchlist</span> : (
                    <button type="button" onClick={() => add(i.symbol)}
                            className="rounded border border-[#3A3630] px-2 py-0.5 text-[#D8D3C8] hover:border-[#544A32] cursor-pointer">
                      + Watch
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {result && result.instruments.length === 0 && <p className="p-4 text-xs text-[#847F75]">No matches.</p>}
      </div>
      {result && result.total_matches > result.instruments.length && (
        <p className="text-[11px] text-[#847F75]">Showing {result.instruments.length} of {result.total_matches.toLocaleString('en-US')} matches; refine the search.</p>
      )}
    </section>
  );
}

// ---------------- AMT / provenance ----------------

const MIGRATION: Record<string, string> = {
  higher_separated: 'Value higher (no overlap)', lower_separated: 'Value lower (no overlap)',
  higher_overlapping: 'Value higher (overlapping)', lower_overlapping: 'Value lower (overlapping)',
  unchanged: 'Value unchanged', unknown: 'Unknown',
};

export function AmtSummary({ analysis }: { analysis: AmtAnalysis }) {
  if (analysis.status === 'unavailable') return <DataStatePanel kind="unavailable" message={analysis.reason} compact />;
  const p = analysis.previous_profile;
  const c = analysis.current_profile;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Regime" value={analysis.regime?.regime ?? '—'} note={analysis.regime?.message} />
        <Stat label="Value migration" value={<span className="text-sm">{MIGRATION[analysis.value_migration?.state ?? 'unknown']}</span>} />
        <Stat label="Prior session value" value={p ? `${p.val} – ${p.vah}` : '—'} note={p ? `POC ${p.poc} · ${p.periods} periods` : 'no bars'} />
        <Stat label="Current session value" value={c ? `${c.val} – ${c.vah}` : '—'} note={c ? `POC ${c.poc} · ${c.periods} periods` : 'no bars yet'} />
      </div>
      <p className="text-[11px] text-[#847F75]">
        <DataBadge kind="live" label="Broker OHLC" /> {analysis.profile_label} · session {analysis.session?.date} ({analysis.session?.rule}) ·
        acceptance: {analysis.acceptance?.message ?? 'n/a'}
      </p>
    </div>
  );
}

export function StrategyStatusList({ analysis }: { analysis: AmtAnalysis }) {
  if (!analysis.strategies) return <p className="text-xs text-[#847F75]">No strategy evaluation (no profile yet).</p>;
  return (
    <ul className="space-y-2">
      {Object.values(analysis.strategies).map((s) => (
        <li key={s.strategy} className="rounded-lg border border-[#22211E] bg-[#11110F] p-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-[#F1EFEA]">{s.strategy.replace(/_/g, ' ')}</span>
            <DataBadge kind={s.eligible ? 'live' : s.order_flow_inputs === 'unavailable' ? 'unavailable' : 'stale'} label={s.status.replace(/_/g, ' ')} />
            {s.direction && <span className={s.direction === 'bullish' ? 'text-[#4ADEA8]' : 'text-[#F27979]'}>{s.direction}</span>}
          </div>
          <p className="mt-1 text-[#9A958B]">{s.reasons.join(' ')}</p>
          {s.note && <p className="mt-1 text-[#C9A65C]">{s.note}</p>}
        </li>
      ))}
    </ul>
  );
}

export function ProvenanceTable({ analysis }: { analysis: AmtAnalysis }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-[#22211E]">
      <table className="w-full text-xs">
        <thead className="bg-[#11110F] text-[#7F7A70]">
          <tr><th className={th}>Metric</th><th className={th}>Availability</th><th className={th}>Source</th><th className={th}>Method / reason</th></tr>
        </thead>
        <tbody className="divide-y divide-[#1A1917]">
          {(analysis.provenance ?? []).map((p) => (
            <tr key={p.metric}>
              <td className={`${td} font-mono text-[#D8D3C8]`}>{p.metric}</td>
              <td className={td}><DataBadge kind={p.available ? 'live' : 'unavailable'} label={p.available ? 'Available' : 'Unavailable'} /></td>
              <td className={`${td} text-[#9A958B]`}>{p.source}</td>
              <td className={`${td} text-[#847F75]`}>{p.available ? p.method : p.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------- signals / positions / orders ----------------

const STATUS_TONE: Record<string, string> = {
  DETECTED: 'text-[#847F75]', CONFIRMED: 'text-[#C8D0DE]', RISK_VALIDATED: 'text-[#C8D0DE]', PUBLISHED: 'text-[#E2C27E]',
  EXECUTION_ELIGIBLE: 'text-[#E2C27E]', EXECUTED: 'text-[#4ADEA8]', MONITORED: 'text-[#4ADEA8]', CLOSED: 'text-[#B5B0A6]',
  ANALYSED: 'text-[#B5B0A6]', REJECTED: 'text-[#F27979]',
};

export function SignalsTable({ signals }: { signals: Signal[] }) {
  if (!signals.length) {
    return <DataStatePanel kind="empty" title="No signals yet"
      message="Setups appear as DETECTED when a strategy sees a direction; they are only published once every confirmation of the original model is met." compact />;
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-[#22211E]">
      <table className="w-full text-xs">
        <thead className="bg-[#11110F] text-[#7F7A70]">
          <tr><th className={th}>Time</th><th className={th}>Symbol</th><th className={th}>Strategy</th><th className={th}>Direction</th>
            <th className={th}>Status</th><th className={`${th} text-right`}>Entry</th><th className={`${th} text-right`}>SL</th>
            <th className={`${th} text-right`}>TP</th><th className={th}>Why</th></tr>
        </thead>
        <tbody className="divide-y divide-[#1A1917]">
          {signals.map((s) => (
            <tr key={s.id}>
              <td className={`${td} font-mono text-[#847F75]`}>{fmtTime(s.created_at).slice(5, 16)}</td>
              <td className={`${td} font-mono text-[#E2C27E]`}>{s.symbol}</td>
              <td className={`${td} text-[#D8D3C8]`}>{s.strategy.replace(/_/g, ' ')}</td>
              <td className={`${td} ${s.direction === 'bullish' ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{s.direction ?? '—'}</td>
              <td className={`${td} font-semibold ${STATUS_TONE[s.status] ?? ''}`}>{s.status}</td>
              <td className={`${td} text-right font-mono`}>{s.entry ?? '—'}</td>
              <td className={`${td} text-right font-mono`}>{s.stop_loss ?? '—'}</td>
              <td className={`${td} text-right font-mono`}>{s.take_profit ?? '—'}</td>
              <td className={`${td} text-[#847F75] max-w-[280px] truncate`} title={s.reasons.join(' ')}>{s.reasons.join(' ') || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PositionsTable({ positions }: { positions: LivePosition[] }) {
  if (!positions.length) return <DataStatePanel kind="empty" title="No open positions" message="The MT5 account has no open positions." compact />;
  return (
    <div className="overflow-x-auto rounded-lg border border-[#22211E]">
      <table className="w-full text-xs">
        <thead className="bg-[#11110F] text-[#7F7A70]">
          <tr><th className={th}>Ticket</th><th className={th}>Symbol</th><th className={th}>Side</th><th className={`${th} text-right`}>Volume</th>
            <th className={`${th} text-right`}>Entry</th><th className={`${th} text-right`}>Current</th><th className={`${th} text-right`}>SL</th>
            <th className={`${th} text-right`}>TP</th><th className={`${th} text-right`}>Floating P/L</th><th className={th}>Source</th></tr>
        </thead>
        <tbody className="divide-y divide-[#1A1917] font-mono tabular-nums">
          {positions.map((p) => (
            <tr key={p.ticket}>
              <td className={td}>{p.ticket}</td>
              <td className={`${td} text-[#E2C27E]`}>{p.symbol}</td>
              <td className={`${td} ${p.side === 'buy' ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{p.side.toUpperCase()}</td>
              <td className={`${td} text-right`}>{p.volume}</td>
              <td className={`${td} text-right`}>{p.entry_price}</td>
              <td className={`${td} text-right`}>{p.current_price}</td>
              <td className={`${td} text-right ${p.stop_loss ? '' : 'text-[#F27979]'}`}>{p.stop_loss ?? 'NONE'}</td>
              <td className={`${td} text-right`}>{p.take_profit ?? '—'}</td>
              <td className={`${td} text-right ${p.floating_profit >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{fmtMoney(p.floating_profit)}</td>
              <td className={`${td} font-sans text-[#847F75]`}>{p.source === 'tradepilot' ? 'TradePilot' : 'Manual / other'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function OrdersTable({ orders }: { orders: OrderRecord[] }) {
  if (!orders.length) return <DataStatePanel kind="empty" title="No TradePilot orders" message="Orders appear here once DEMO_AUTO sends one." compact />;
  return (
    <div className="overflow-x-auto rounded-lg border border-[#22211E]">
      <table className="w-full text-xs">
        <thead className="bg-[#11110F] text-[#7F7A70]">
          <tr><th className={th}>Created</th><th className={th}>Symbol</th><th className={th}>Side</th><th className={`${th} text-right`}>Volume</th>
            <th className={th}>Status</th><th className={th}>MT5 ticket</th><th className={`${th} text-right`}>Fill</th>
            <th className={`${th} text-right`}>SL / TP</th><th className={th}>Close</th><th className={`${th} text-right`}>Result</th><th className={th}>Message</th></tr>
        </thead>
        <tbody className="divide-y divide-[#1A1917]">
          {orders.map((o) => (
            <tr key={o.id}>
              <td className={`${td} font-mono text-[#847F75]`}>{fmtTime(o.created_at).slice(5, 16)}</td>
              <td className={`${td} font-mono text-[#E2C27E]`}>{o.symbol}</td>
              <td className={td}>{o.side.toUpperCase()}</td>
              <td className={`${td} text-right font-mono`}>{o.volume}</td>
              <td className={`${td} font-semibold`}>{o.status}</td>
              <td className={`${td} font-mono`}>{o.order_ticket ?? '—'}</td>
              <td className={`${td} text-right font-mono`}>{o.fill_price ?? '—'}</td>
              <td className={`${td} text-right font-mono`}>{o.stop_loss} / {o.take_profit ?? '—'}</td>
              <td className={`${td} text-[#9A958B]`}>{o.close_reason?.replace(/_/g, ' ') ?? '—'}</td>
              <td className={`${td} text-right font-mono ${(o.profit ?? 0) >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'}`}>{o.profit === null ? '—' : fmtMoney(o.profit)}</td>
              <td className={`${td} text-[#847F75] max-w-[240px] truncate`} title={o.message ?? ''}>{o.message ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------- notification centre ----------------

const SEVERITY_COLOUR: Record<string, string> = {
  info: 'border-[#2C2A24]', success: 'border-[#2B4E40]', warning: 'border-[#5C4A24]', critical: 'border-[#5C2A2A]',
};

export function NotificationList({ limit }: { limit?: number }) {
  const state = useNotifications();
  const items = useMemo(() => [...state.notifications].reverse().slice(0, limit ?? 300), [state.notifications, limit]);
  if (!items.length) {
    return <DataStatePanel kind="empty" title="No notifications"
      message={state.connection === 'open' ? 'Connected. New events appear here in real time.' : `Notification connection: ${state.connection}.`} compact />;
  }
  return (
    <ul className="space-y-2">
      {items.map((n) => (
        <li key={n.id} className={`rounded-lg border ${SEVERITY_COLOUR[n.severity]} bg-[#11110F] p-3 text-xs`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className={`font-semibold ${n.read ? 'text-[#B5B0A6]' : 'text-[#F1EFEA]'}`}>{n.title}</span>
            <span className="font-mono text-[10px] text-[#78736A]">{fmtTime(n.created_at)}</span>
          </div>
          <p className="mt-1 text-[#9A958B]">{n.message}</p>
          <p className="mt-1 text-[10px] uppercase tracking-wide text-[#5E5A52]">{n.kind.replace(/_/g, ' ')}</p>
        </li>
      ))}
    </ul>
  );
}

export function NotificationBell() {
  const state = useNotifications();
  const [open, setOpen] = useState(false);
  const [permission, setPermission] = useState<string>(
    (globalThis as { Notification?: typeof Notification }).Notification?.permission ?? 'unsupported');
  if (getRuntimeApiConfig().dataMode !== 'live') return null;

  const markRead = async () => {
    notificationStore.markAllReadLocally();
    try { await platformApi.markNotificationsRead(); } catch { /* read state is cosmetic */ }
  };

  return (
    <div className="relative">
      <button type="button" aria-label={`Notifications (${state.unread} unread)`} onClick={() => setOpen((v) => !v)}
              className="relative rounded-md border border-[#272622] bg-[#161614] p-1.5 text-[#B5B0A6] hover:border-[#544A32] cursor-pointer">
        <Bell className="h-4 w-4" />
        {state.unread > 0 && (
          <span className="absolute -right-1.5 -top-1.5 min-w-[16px] rounded-full bg-[#E2C27E] px-1 text-center text-[10px] font-bold text-[#121210]">
            {state.unread > 99 ? '99+' : state.unread}
          </span>
        )}
        <span className={`absolute -bottom-0.5 -right-0.5 h-1.5 w-1.5 rounded-full ${state.connection === 'open' ? 'bg-[#4ADEA8]' : 'bg-[#F0B35A]'}`} />
      </button>
      {open && (
        <div className="absolute right-0 z-50 mt-2 w-[min(92vw,380px)] rounded-xl border border-[#2C2A24] bg-[#141412] p-3 shadow-2xl">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold text-[#F1EFEA]">Notifications · {state.connection}</span>
            <div className="flex items-center gap-2">
              {permission !== 'granted' && permission !== 'unsupported' && (
                <button type="button" className="text-[11px] text-[#C9A65C] cursor-pointer"
                        onClick={async () => setPermission(await requestBrowserNotifications())}>Enable browser alerts</button>
              )}
              <button type="button" className="text-[11px] text-[#9A958B] cursor-pointer" onClick={markRead}>Mark all read</button>
              <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="cursor-pointer text-[#847F75]"><X className="h-3.5 w-3.5" /></button>
            </div>
          </div>
          <div className="max-h-[60vh] overflow-y-auto"><NotificationList limit={50} /></div>
        </div>
      )}
    </div>
  );
}

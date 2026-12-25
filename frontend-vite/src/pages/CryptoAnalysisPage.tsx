/**
 * Crypto Elliott Wave (Slice 3): market overview, instrument explorer, multi-instrument scanner and
 * instrument detail. Every row is keyed by the stable instrument ID and shows the exact broker symbol.
 * Analysis only: no order, trade, paper or execution control exists on this page, and nothing here
 * starts analysis or data collection (both run only in explicitly enabled backend runners).
 */
import { useMemo, useState } from 'react';
import { DataNotice, DataStatePanel, SectionHeader, SegmentedControl } from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import { scaleY } from '../lib/api/elliottWave';
import {
  CRYPTO_TIMEFRAMES,
  analysisGroup,
  analysisText,
  conflictText,
  countText,
  fmtScore,
  fmtTime,
  invalidationText,
  positionText,
  useCryptoAlerts,
  useCryptoCandles,
  useCryptoDetail,
  useCryptoEvents,
  useCryptoHistory,
  useCryptoOverview,
  useCryptoScanner,
  useCryptoScenarios,
  type CryptoAnalysisRow,
  type CryptoCandle,
  type CryptoInvalidation,
  type CryptoOverviewItem,
  type CryptoProfile,
} from '../lib/api/cryptoAnalysis';

type Tab = 'overview' | 'explorer' | 'scanner' | 'detail';
const TABS: { value: Tab; label: string }[] = [
  { value: 'overview', label: 'Market Overview' },
  { value: 'explorer', label: 'Instrument Explorer' },
  { value: 'scanner', label: 'Elliott Wave Scanner' },
  { value: 'detail', label: 'Instrument Detail' },
];

const GROUP_CLASS = {
  ok: 'border-[#2F4A3A] text-[#7FD1A0]',
  wait: 'border-[#4A4232] text-[#D9B970]',
  bad: 'border-[#4A2F2F] text-[#F27979]',
  off: 'border-[#2C2A24] text-[#8F8A80]',
};
const INPUT = 'ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]';

function Chip({ status, actionable }: { status: string | null | undefined; actionable?: boolean | null }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] ${GROUP_CLASS[analysisGroup(status, actionable)]}`}>
      {analysisText(status)}
    </span>
  );
}
function Th({ children }: { children: React.ReactNode }) {
  return <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-left text-[11px] font-medium text-[#8F8A80]">{children}</th>;
}
function Td({ children, mono = false }: { children: React.ReactNode; mono?: boolean }) {
  return <td className={`whitespace-nowrap px-2 py-1.5 text-xs text-[#D8D4CC] ${mono ? 'font-mono' : ''}`}>{children}</td>;
}
function errorKind(error: string | null): 'unavailable' | 'error' {
  return error && /503|disabled|401|403|denied/i.test(error) ? 'unavailable' : 'error';
}
function OpenButton({ symbol, onClick }: { symbol: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="font-medium text-[#F1EFEA] underline-offset-2 hover:underline cursor-pointer">
      {symbol}
    </button>
  );
}

// ---------------------------------------------------------------- overview

function OverviewView({ profile, onOpen }: { profile: CryptoProfile; onOpen: (id: string) => void }) {
  const [ref, setRef] = useState('H1');
  const ov = useCryptoOverview(profile, ref);
  const items = ov.data?.items ?? [];
  if (ov.error && !ov.data) return <DataStatePanel kind={errorKind(ov.error)} message={ov.error} onRetry={ov.refresh} />;
  if (ov.loading && !ov.data) return <DataStatePanel kind="loading" message="Loading the crypto market overview." />;
  if (items.length === 0) {
    return <DataStatePanel kind="empty" title="No crypto instruments registered"
      message="The registry fills from an approved discovery; candles from the crypto data runner; analysis from the crypto analysis runner." />;
  }
  return (
    <section aria-label="Crypto market overview" className="space-y-3">
      {ov.error && <DataNotice>Showing the last good overview; refresh failed: {ov.error}</DataNotice>}
      <label className="text-xs text-[#9A958B]">
        Reference timeframe
        <select value={ref} onChange={(e) => setRef(e.target.value)} className={INPUT}>
          {CRYPTO_TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
        </select>
      </label>
      <div className="surface-panel overflow-x-auto rounded-xl">
        <table className="min-w-full">
          <caption className="sr-only">Crypto instruments with data health and the latest {ref} scenario</caption>
          <thead><tr>
            <Th>Symbol</Th><Th>Instrument ID</Th><Th>Data health</Th><Th>Score</Th><Th>Last close</Th><Th>Candle</Th>
            <Th>Freshness</Th><Th>Analysis ({ref})</Th><Th>Count</Th><Th>Direction</Th><Th>Structure</Th>
          </tr></thead>
          <tbody>
            {items.map((i: CryptoOverviewItem) => (
              <tr key={i.instrument_id} className="border-t border-[#1E1D1A] hover:bg-[#161513]">
                <Td><OpenButton symbol={i.symbol} onClick={() => onOpen(i.instrument_id)} /></Td>
                <Td mono>{i.instrument_id}</Td>
                <Td>{i.health?.status ?? '—'}</Td>
                <Td>{fmtScore(i.health?.score)}</Td>
                <Td mono>{i.latest_candle ? String(i.latest_candle.close) : '—'}</Td>
                <Td>{i.latest_candle ? `${i.latest_candle.timeframe} ${fmtTime(i.latest_candle.time)}` : '—'}</Td>
                <Td>{i.latest_candle?.freshness ?? '—'}</Td>
                <Td><Chip status={i.latest_scenario?.status} actionable={i.latest_scenario?.actionable} /></Td>
                <Td>{countText(i.latest_scenario?.count)}</Td>
                <Td>{i.latest_scenario?.direction ?? '—'}</Td>
                <Td>{i.latest_scenario?.structure ?? '—'}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- explorer

function ExplorerView({ profile, onOpen }: { profile: CryptoProfile; onOpen: (id: string) => void }) {
  const ov = useCryptoOverview(profile, 'H1');
  const [search, setSearch] = useState('');
  const [classification, setClassification] = useState('');
  const [activeOnly, setActiveOnly] = useState(false);
  const items = (ov.data?.items ?? []).filter((i) =>
    (!search || i.symbol.toLowerCase().includes(search.toLowerCase()) || i.instrument_id.toLowerCase().includes(search.toLowerCase()))
    && (!classification || i.classification === classification) && (!activeOnly || i.active));
  const classes = Array.from(new Set((ov.data?.items ?? []).map((i) => i.classification))).sort();
  if (ov.error && !ov.data) return <DataStatePanel kind={errorKind(ov.error)} message={ov.error} onRetry={ov.refresh} />;
  if (ov.loading && !ov.data) return <DataStatePanel kind="loading" message="Loading instruments." />;
  return (
    <section aria-label="Instrument explorer" className="space-y-3">
      <div className="flex flex-wrap gap-3">
        <label className="text-xs text-[#9A958B]">Search
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Symbol or instrument ID" className={INPUT} />
        </label>
        <label className="text-xs text-[#9A958B]">Classification
          <select value={classification} onChange={(e) => setClassification(e.target.value)} className={INPUT}>
            <option value="">All</option>
            {classes.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs text-[#9A958B]">
          <input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} /> Active only
        </label>
      </div>
      {items.length === 0 ? <DataStatePanel kind="empty" message="No instrument matches these filters." /> : (
        <div className="surface-panel overflow-x-auto rounded-xl">
          <table className="min-w-full">
            <caption className="sr-only">Registered crypto instruments and per-timeframe analysis status</caption>
            <thead><tr>
              <Th>Symbol</Th><Th>Description</Th><Th>Classification</Th><Th>Active</Th><Th>Market Watch</Th><Th>Analysis</Th>
              {CRYPTO_TIMEFRAMES.map((tf) => <Th key={tf}>{tf}</Th>)}
            </tr></thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.instrument_id} className="border-t border-[#1E1D1A] hover:bg-[#161513]">
                  <Td><OpenButton symbol={i.symbol} onClick={() => onOpen(i.instrument_id)} /></Td>
                  <Td>{i.description ?? '—'}</Td>
                  <Td>{i.classification}</Td>
                  <Td>{i.active ? 'yes' : 'no (history kept)'}</Td>
                  <Td>{i.selection_status}</Td>
                  <Td>{i.analysis_enabled ? 'enabled' : 'disabled'}</Td>
                  {CRYPTO_TIMEFRAMES.map((tf) => <Td key={tf}><Chip status={i.analysis[tf]} /></Td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- scanner

function ScannerView({ profile, onOpen }: { profile: CryptoProfile; onOpen: (id: string, tf: string) => void }) {
  const [search, setSearch] = useState('');
  const [timeframe, setTimeframe] = useState('');
  const [direction, setDirection] = useState('');
  const [actionableOnly, setActionableOnly] = useState(false);
  const scan = useCryptoScanner({ search, timeframe: timeframe || undefined, direction: direction || undefined,
    actionable: actionableOnly ? true : undefined, profile, limit: 500 });
  const rows = scan.data?.items ?? [];
  return (
    <section aria-label="Crypto Elliott Wave scanner" className="space-y-3">
      <div className="flex flex-wrap gap-3">
        <label className="text-xs text-[#9A958B]">Search
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Symbol or instrument ID" className={INPUT} />
        </label>
        <label className="text-xs text-[#9A958B]">Timeframe
          <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className={INPUT}>
            <option value="">All</option>
            {CRYPTO_TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
          </select>
        </label>
        <label className="text-xs text-[#9A958B]">Direction
          <select value={direction} onChange={(e) => setDirection(e.target.value)} className={INPUT}>
            <option value="">Any</option><option value="BULLISH">Bullish</option><option value="BEARISH">Bearish</option>
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs text-[#9A958B]">
          <input type="checkbox" checked={actionableOnly} onChange={(e) => setActionableOnly(e.target.checked)} /> Actionable data only
        </label>
      </div>
      {scan.error && !scan.data ? <DataStatePanel kind={errorKind(scan.error)} message={scan.error} onRetry={scan.refresh} />
        : scan.loading && !scan.data ? <DataStatePanel kind="loading" message="Loading scanner rows." />
        : rows.length === 0 ? <DataStatePanel kind="empty" title="No analysis yet" message="The crypto analysis runner is disabled by default; no stream has been analysed." />
        : (
          <div className="surface-panel overflow-x-auto rounded-xl">
            <table className="min-w-full">
              <caption className="sr-only">Per-instrument, per-timeframe Elliott Wave analysis</caption>
              <thead><tr>
                <Th>Symbol</Th><Th>TF</Th><Th>Status</Th><Th>Data</Th><Th>Candle</Th><Th>Count</Th><Th>Position</Th>
                <Th>Structure</Th><Th>Direction</Th><Th>Alternatives</Th><Th>Invalidation</Th><Th>Evidence score</Th>
              </tr></thead>
              <tbody>
                {rows.map((r: CryptoAnalysisRow) => (
                  <tr key={`${r.instrument_id}|${r.timeframe}`} className="border-t border-[#1E1D1A] hover:bg-[#161513]">
                    <Td><OpenButton symbol={r.symbol} onClick={() => onOpen(r.instrument_id, r.timeframe)} /></Td>
                    <Td>{r.timeframe}</Td>
                    <Td><Chip status={r.status} actionable={r.actionable} /></Td>
                    <Td>{r.data_status ?? '—'} {r.data_score !== null ? `(${fmtScore(r.data_score)})` : ''}</Td>
                    <Td>{fmtTime(r.candle_time)}</Td>
                    <Td>{countText(r.count)}</Td>
                    <Td>{positionText(r.position)}</Td>
                    <Td>{r.structure ?? '—'}</Td>
                    <Td>{r.direction ?? '—'}</Td>
                    <Td>{r.alternatives.length}</Td>
                    <Td mono>{invalidationText(r.invalidation)}</Td>
                    <Td>{fmtScore(r.confidence?.score)}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </section>
  );
}

// ---------------------------------------------------------------- detail

function CandleChart({ candles, invalidation }: { candles: CryptoCandle[]; invalidation: CryptoInvalidation | null }) {
  const width = 720;
  const height = 220;
  if (candles.length < 2) return <DataStatePanel kind="empty" compact message="No stored candles for this timeframe." />;
  const levels = candles.flatMap((c) => [c.high, c.low]).concat(invalidation ? [invalidation.level] : []);
  const lo = Math.min(...levels);
  const hi = Math.max(...levels);
  const step = width / candles.length;
  return (
    <svg role="img" aria-label="Stored candles with the primary invalidation level" viewBox={`0 0 ${width} ${height}`} className="w-full">
      {candles.map((c, i) => {
        const x = i * step + step / 2;
        const up = c.close >= c.open;
        return (
          <g key={c.time}>
            <line x1={x} x2={x} y1={scaleY(c.high, lo, hi, height)} y2={scaleY(c.low, lo, hi, height)} stroke="#5A564E" />
            <rect x={x - Math.max(step * 0.35, 0.5)} width={Math.max(step * 0.7, 1)}
              y={scaleY(Math.max(c.open, c.close), lo, hi, height)}
              height={Math.max(Math.abs(scaleY(c.open, lo, hi, height) - scaleY(c.close, lo, hi, height)), 1)}
              fill={up ? '#7FD1A0' : '#F27979'} />
          </g>
        );
      })}
      {invalidation && (
        <line x1={0} x2={width} y1={scaleY(invalidation.level, lo, hi, height)} y2={scaleY(invalidation.level, lo, hi, height)}
          stroke="#D9B970" strokeDasharray="4 3" />
      )}
    </svg>
  );
}

function DetailView({ id, profile, timeframe, setTimeframe }: { id: string | null; profile: CryptoProfile; timeframe: string; setTimeframe: (tf: string) => void }) {
  const detail = useCryptoDetail(id, profile);
  const candles = useCryptoCandles(id, timeframe);
  const history = useCryptoHistory(id, timeframe);
  const scenarios = useCryptoScenarios(id, timeframe);
  const alerts = useCryptoAlerts(id);
  const events = useCryptoEvents(id);
  if (!id) return <DataStatePanel kind="empty" title="No instrument selected" message="Open an instrument from the overview, explorer or scanner." />;
  if (detail.error && !detail.data) return <DataStatePanel kind={errorKind(detail.error)} message={detail.error} onRetry={detail.refresh} />;
  if (!detail.data) return <DataStatePanel kind="loading" message="Loading instrument detail." />;
  const d = detail.data;
  const row = d.analysis.find((a) => a.timeframe === timeframe) ?? null;
  return (
    <section aria-label={`Instrument detail ${d.instrument.symbol}`} className="space-y-4">
      <div className="surface-panel flex flex-wrap gap-x-6 gap-y-2 rounded-xl px-4 py-3 text-xs text-[#B5B0A6]">
        <span>Symbol: <strong className="text-[#F1EFEA]">{d.instrument.symbol}</strong></span>
        <span className="font-mono">{d.instrument.instrument_id}</span>
        <span>Classification: {d.instrument.classification}</span>
        <span>{d.instrument.active ? 'Active' : 'Inactive (history kept)'}</span>
        <span>Data health: {d.health?.status ?? '—'} ({fmtScore(d.health?.score)})</span>
        <span>{conflictText(d.mtf)}</span>
      </div>
      <SegmentedControl ariaLabel="Timeframe" value={timeframe as (typeof CRYPTO_TIMEFRAMES)[number]} onChange={setTimeframe}
        options={CRYPTO_TIMEFRAMES.map((tf) => ({ value: tf, label: tf }))} />
      <div className="surface-panel rounded-xl p-3">
        <CandleChart candles={candles.data?.items ?? []} invalidation={row?.invalidation ?? null} />
      </div>
      <div className="surface-panel rounded-xl px-4 py-3 text-xs text-[#B5B0A6]">
        {row ? (
          <div className="flex flex-wrap gap-x-6 gap-y-1">
            <span><Chip status={row.status} actionable={row.actionable} /></span>
            <span>Count: <strong className="text-[#F1EFEA]">{countText(row.count)}</strong></span>
            <span>Position: {positionText(row.position)}</span>
            <span>Structure: {row.structure ?? '—'}</span>
            <span>Direction: {row.direction ?? '—'}</span>
            <span>Invalidation: {invalidationText(row.invalidation)}</span>
            <span>Evidence score: {fmtScore(row.confidence?.score)} (not a probability)</span>
            <span>Candle used: {fmtTime(row.candle_time)}</span>
            {row.reason && <span className="w-full text-[#D9B970]">{row.reason}</span>}
            {row.alternatives.length > 0 && (
              <span className="w-full">Alternatives: {row.alternatives.map((a) => `${a.template} ${a.name} ${a.stage}/${a.expected_legs}`).join(' · ')}</span>
            )}
          </div>
        ) : <span>No analysis for {timeframe}.</span>}
      </div>
      <div className="surface-panel overflow-x-auto rounded-xl">
        <table className="min-w-full">
          <caption className="px-2 py-1.5 text-left text-xs text-[#9A958B]">Multi-timeframe context (independent; conflicts are reported, not reconciled)</caption>
          <thead><tr><Th>TF</Th><Th>Status</Th><Th>Count</Th><Th>Position</Th><Th>Structure</Th><Th>Direction</Th><Th>Candle</Th></tr></thead>
          <tbody>
            {d.mtf.frames.map((f) => (
              <tr key={f.timeframe} className="border-t border-[#1E1D1A]">
                <Td>{f.timeframe}</Td><Td><Chip status={f.status} actionable={f.actionable} /></Td><Td>{countText(f.count)}</Td>
                <Td>{positionText(f.position)}</Td><Td>{f.structure ?? '—'}</Td><Td>{f.direction ?? '—'}</Td><Td>{fmtTime(f.candle_time)}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="surface-panel overflow-x-auto rounded-xl">
          <table className="min-w-full">
            <caption className="px-2 py-1.5 text-left text-xs text-[#9A958B]">Scenario history ({timeframe})</caption>
            <thead><tr><Th>Known at</Th><Th>Profile</Th><Th>Role</Th><Th>Scenario</Th><Th>Bias</Th><Th>Status</Th></tr></thead>
            <tbody>
              {(scenarios.data?.items ?? []).slice(0, 60).map((s) => (
                <tr key={s.revision_id} className="border-t border-[#1E1D1A]">
                  <Td>{fmtTime(s.knowledge_time)}</Td><Td>{s.profile === 'CLASSIC_PROFILE' ? 'Classic' : 'Modern'}</Td><Td>{s.role}</Td>
                  <Td mono>{s.scenario_id.slice(0, 10)}</Td><Td>{s.payload.bias ?? '—'}</Td><Td>{s.status}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="surface-panel overflow-x-auto rounded-xl">
          <table className="min-w-full">
            <caption className="px-2 py-1.5 text-left text-xs text-[#9A958B]">Snapshots ({timeframe})</caption>
            <thead><tr><Th>Candle known at</Th><Th>Status</Th><Th>Actionable</Th><Th>Snapshot</Th></tr></thead>
            <tbody>
              {(history.data?.items ?? []).map((h) => (
                <tr key={h.snapshot_id} className="border-t border-[#1E1D1A]">
                  <Td>{fmtTime(h.knowledge_time)}</Td><Td>{analysisText(h.analysis_status)}</Td><Td>{h.actionable ? 'yes' : 'no'}</Td>
                  <Td mono>{h.snapshot_id.slice(0, 12)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="surface-panel overflow-x-auto rounded-xl">
          <table className="min-w-full">
            <caption className="px-2 py-1.5 text-left text-xs text-[#9A958B]">Analytical alerts (no order is implied)</caption>
            <thead><tr><Th>Created</Th><Th>TF</Th><Th>Category</Th><Th>Title</Th><Th>State</Th></tr></thead>
            <tbody>
              {(alerts.data?.items ?? []).map((a) => (
                <tr key={a.id} className="border-t border-[#1E1D1A]">
                  <Td>{a.created_at.slice(0, 16).replace('T', ' ')}</Td><Td>{a.timeframe ?? '—'}</Td><Td>{a.category}</Td>
                  <Td>{a.title}</Td><Td>{a.state}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="surface-panel overflow-x-auto rounded-xl">
          <table className="min-w-full">
            <caption className="px-2 py-1.5 text-left text-xs text-[#9A958B]">Analysis events (errors, quality rejections, scenario updates)</caption>
            <thead><tr><Th>At</Th><Th>TF</Th><Th>Event</Th></tr></thead>
            <tbody>
              {(events.data?.items ?? []).slice(0, 60).map((e) => (
                <tr key={e.id} className="border-t border-[#1E1D1A]">
                  <Td>{e.at.slice(0, 16).replace('T', ' ')}</Td><Td>{e.timeframe ?? '—'}</Td><Td>{e.kind}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- page

export function CryptoAnalysisPage() {
  const [tab, setTab] = useState<Tab>('overview');
  const [profile, setProfile] = useState<CryptoProfile>('CLASSIC_PROFILE');
  const [id, setId] = useState<string | null>(null);
  const [timeframe, setTimeframe] = useState<string>('H1');
  const mock = getRuntimeApiConfig().dataMode === 'mock';
  const open = useMemo(() => (iid: string, tf?: string) => { setId(iid); if (tf) setTimeframe(tf); setTab('detail'); }, []);
  return (
    <div className="space-y-5">
      <SectionHeader
        meta="Analysis only · No orders · Evidence scores are not probabilities"
        title="Crypto Elliott Wave"
        subtitle="Every registered crypto instrument analysed independently on seven timeframes with the validated Elliott engine."
        action={
          <SegmentedControl ariaLabel="Profile" value={profile} onChange={setProfile}
            options={[{ value: 'CLASSIC_PROFILE', label: 'Classic' }, { value: 'MODERN_PROFILE', label: 'Modern' }]} />
        }
      />
      {mock ? (
        <DataStatePanel kind="unavailable" title="Live backend required"
          message="Crypto analysis uses only stored broker candles. Switch the data mode to live in Settings; nothing is simulated here." />
      ) : (
        <>
          <div className="max-w-full overflow-x-auto">
            <SegmentedControl ariaLabel="Crypto analysis views" value={tab} onChange={setTab} options={TABS} />
          </div>
          {tab === 'overview' && <OverviewView profile={profile} onOpen={open} />}
          {tab === 'explorer' && <ExplorerView profile={profile} onOpen={open} />}
          {tab === 'scanner' && <ScannerView profile={profile} onOpen={open} />}
          {tab === 'detail' && <DetailView id={id} profile={profile} timeframe={timeframe} setTimeframe={setTimeframe} />}
        </>
      )}
    </div>
  );
}

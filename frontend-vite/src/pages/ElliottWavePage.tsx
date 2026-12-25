/**
 * Elliott Wave Intelligence: universal scanner, instrument analysis,
 * multi-timeframe matrix, trajectory explorer, alerts centre and coverage
 * diagnostics. Analysis only: there is no order, trade or execution control
 * anywhere on this page.
 */
import { useMemo, useState } from 'react';
import { DataNotice, DataStatePanel, SectionHeader, SegmentedControl } from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';
import {
  EW_ALERT_CATEGORIES,
  EW_ALERT_VIEWS,
  alertIsActionable,
  alertStateText,
  priorityText,
  EW_TIMEFRAMES,
  decisionCounts,
  disputedTags,
  directionText,
  ewActions,
  fmtLevel,
  fmtPct,
  fmtUtc,
  freshness,
  freshnessText,
  horizonText,
  isDisputedInterpretation,
  profileLabel,
  scaleY,
  stateGroup,
  stateText,
  useEwAlerts,
  useEwCoverage,
  useEwDiagnostics,
  useEwMtf,
  useEwResults,
  useEwSnapshot,
  useEwStatus,
  zoneText,
  type EwCandidate,
  type EwProfile,
  type EwScannerRow,
  type EwSnapshot,
} from '../lib/api/elliottWave';

type Tab = 'scanner' | 'analysis' | 'mtf' | 'trajectory' | 'alerts' | 'diagnostics';

const TABS: { value: Tab; label: string }[] = [
  { value: 'scanner', label: 'Scanner' },
  { value: 'analysis', label: 'Analysis' },
  { value: 'mtf', label: 'MTF Matrix' },
  { value: 'trajectory', label: 'Trajectories' },
  { value: 'alerts', label: 'Alerts' },
  { value: 'diagnostics', label: 'Coverage' },
];

const GROUP_CLASS = {
  ok: 'border-[#2F4A3A] text-[#7FD1A0]',
  wait: 'border-[#4A4232] text-[#D9B970]',
  bad: 'border-[#4A2F2F] text-[#F27979]',
  off: 'border-[#2C2A24] text-[#8F8A80]',
};

function StateChip({ state }: { state: string | null | undefined }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] ${GROUP_CLASS[stateGroup(state)]}`}>
      {stateText(state)}
    </span>
  );
}

function errorKind(error: string | null): 'unavailable' | 'error' {
  return error && /503|disabled|401|403|denied/i.test(error) ? 'unavailable' : 'error';
}

function Th({ children }: { children: React.ReactNode }) {
  return <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-left text-[11px] font-medium text-[#8F8A80]">{children}</th>;
}
function Td({ children, mono = false }: { children: React.ReactNode; mono?: boolean }) {
  return <td className={`whitespace-nowrap px-2 py-1.5 text-xs text-[#D8D4CC] ${mono ? 'font-mono' : ''}`}>{children}</td>;
}

// ---------------------------------------------------------------- header strip

function StatusStrip() {
  const status = useEwStatus();
  const coverage = useEwCoverage();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const s = status.data;
  const c = coverage.data;
  const run = async () => {
    setBusy(true);
    setMessage(null);
    try {
      await ewActions.runScan(false);
      setMessage('Scan batch finished.');
      coverage.refresh();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Scan request failed.');
    } finally {
      setBusy(false);
    }
  };
  if (status.error && !s) {
    return <DataStatePanel kind={errorKind(status.error)} compact message={status.error} onRetry={status.refresh} />;
  }
  return (
    <div className="surface-panel flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl px-4 py-3 text-xs text-[#B5B0A6]">
      <span>Mode: <strong className="text-[#F1EFEA]">{s?.mode ?? '…'}</strong></span>
      <span>MT5: <strong className="text-[#F1EFEA]">{s?.mt5.state ?? '…'}</strong></span>
      <span>Engine {s?.engine_version ?? '…'}</span>
      <span>Background scanner: {s ? (s.scanner_enabled ? 'on' : 'off (opt-in)') : '…'}</span>
      <span>Discovered: {c?.total_discovered ?? '—'}</span>
      <span>Coverage: {fmtPct(c?.coverage_pct)}</span>
      {s && s.rulebook_problems.length > 0 && <span className="text-[#F27979]">Rulebook mismatch: {s.rulebook_problems.length}</span>}
      <button
        type="button"
        onClick={run}
        disabled={busy}
        className="ml-auto rounded-md border border-[#2C2A24] bg-[#191815] px-3 py-1.5 font-medium text-[#D8D4CC] hover:text-[#F1EFEA] disabled:opacity-50 cursor-pointer"
      >
        {busy ? 'Scanning…' : 'Run scan batch'}
      </button>
      {message && <span role="status" className="w-full text-[11px] text-[#9A958B]">{message}</span>}
    </div>
  );
}

// ---------------------------------------------------------------- scanner

function ScannerView({ profile, onOpen }: { profile: EwProfile; onOpen: (symbol: string, timeframe: string) => void }) {
  const [search, setSearch] = useState('');
  const [timeframe, setTimeframe] = useState<string>('');
  const [category, setCategory] = useState('');
  const [direction, setDirection] = useState('');
  const [offset, setOffset] = useState(0);
  const limit = 100;
  const results = useEwResults({ search, timeframe: timeframe || undefined, category: category || undefined, direction: direction || undefined, profile, limit, offset });
  const coverage = useEwCoverage();
  const categories = Object.keys(coverage.data?.by_category ?? {}).sort();
  const rows = results.data?.items ?? [];
  const total = results.data?.total ?? 0;

  return (
    <section aria-label="Universal scanner" className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <label className="text-xs text-[#9A958B]">
          Search
          <input value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} placeholder="Symbol or description"
            className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]" />
        </label>
        <label className="text-xs text-[#9A958B]">
          Timeframe
          <select value={timeframe} onChange={(e) => { setTimeframe(e.target.value); setOffset(0); }}
            className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            <option value="">All</option>
            {EW_TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
          </select>
        </label>
        <label className="text-xs text-[#9A958B]">
          Category
          <select value={category} onChange={(e) => { setCategory(e.target.value); setOffset(0); }}
            className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            <option value="">All</option>
            {categories.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="text-xs text-[#9A958B]">
          Direction
          <select value={direction} onChange={(e) => { setDirection(e.target.value); setOffset(0); }}
            className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            <option value="">Any</option>
            <option value="BULLISH">Bullish</option>
            <option value="BEARISH">Bearish</option>
            <option value="NEUTRAL">Neutral</option>
          </select>
        </label>
      </div>
      {results.error && !results.data ? (
        <DataStatePanel kind={errorKind(results.error)} message={results.error} onRetry={results.refresh} />
      ) : results.loading && !results.data ? (
        <DataStatePanel kind="loading" message="Loading scanner results." />
      ) : rows.length === 0 ? (
        <DataStatePanel kind="empty" title="No instruments scanned yet"
          message="Run a scan batch to discover every symbol the connected MT5 terminal returns." />
      ) : (
        <>
          {results.error && <DataNotice>Showing the last good results; refresh failed: {results.error}</DataNotice>}
          <div className="surface-panel overflow-x-auto rounded-xl">
            <table className="min-w-full">
              <caption className="sr-only">Scanner results for the {profileLabel(profile)} profile</caption>
              <thead><tr>
                <Th>Symbol</Th><Th>Category</Th><Th>TF</Th><Th>Status</Th><Th>Freshness</Th><Th>Last bar</Th>
                <Th>Count</Th><Th>Stage</Th><Th>Direction</Th><Th>Alt.</Th><Th>Zone</Th><Th>Invalidation</Th><Th>Score</Th>
              </tr></thead>
              <tbody>
                {rows.map((r: EwScannerRow) => (
                  <tr key={`${r.symbol}|${r.timeframe ?? ''}`} className="border-t border-[#1E1D1A] hover:bg-[#161513]">
                    <Td>
                      {r.timeframe && r.stream_state === 'ANALYSED' ? (
                        <button type="button" onClick={() => onOpen(r.symbol, r.timeframe as string)}
                          className="font-medium text-[#C9A65C] underline-offset-2 hover:underline cursor-pointer">{r.symbol}</button>
                      ) : <span className="font-medium">{r.symbol}</span>}
                    </Td>
                    <Td>{r.category}</Td>
                    <Td>{r.timeframe ?? '—'}</Td>
                    <Td><span title={r.stream_reason ?? r.instrument_reason ?? ''}><StateChip state={r.stream_state ?? r.instrument_state} /></span></Td>
                    <Td><span title={r.lag_bars !== null && r.lag_bars !== undefined ? `History lag ${r.lag_bars} bar(s)${r.quote_age_seconds !== null && r.quote_age_seconds !== undefined ? `; quote ${Math.round(r.quote_age_seconds)} s old` : ''}` : ''} data-freshness={freshness(r)}>{freshnessText(r)}</span></Td>
                    <Td>{fmtUtc(r.last_bar)}</Td>
                    <Td>{r.count_template ? `${r.count_template} ${r.count_name ?? ''} (${r.count_scale})` : (r.count_status ?? '—')}{r.count_dominant ? ' · dominant' : ''}</Td>
                    <Td>{r.count_stage ?? '—'}</Td>
                    <Td>{directionText(r.count_direction)}</Td>
                    <Td>{r.count_alternates ?? '—'}</Td>
                    <Td mono>{zoneText(r.count_zone)}</Td>
                    <Td mono>{r.count_invalidation ? `${r.count_invalidation.rule_id} ${r.count_invalidation.side} ${r.count_invalidation.level}` : '—'}</Td>
                    <Td mono>{r.count_score === null || r.count_score === undefined ? '—' : r.count_score.toFixed(1)}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center gap-3 text-xs text-[#9A958B]">
            <span>{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
            <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))} className="rounded border border-[#2C2A24] px-2 py-1 disabled:opacity-40 cursor-pointer">Previous</button>
            <button type="button" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)} className="rounded border border-[#2C2A24] px-2 py-1 disabled:opacity-40 cursor-pointer">Next</button>
          </div>
        </>
      )}
      <DataNotice>Scores are evidence diagnostics, not probabilities. A symbol without enough history, a quote or Market Watch selection stays listed with its reason.</DataNotice>
    </section>
  );
}

// ---------------------------------------------------------------- chart

function WaveChart({ snap, candidate }: { snap: EwSnapshot; candidate: EwCandidate | null }) {
  const bars = snap.chart.bars;
  const W = 900;
  const H = 300;
  if (bars.length === 0) return <DataStatePanel kind="empty" compact title="No bars in snapshot" />;
  const lo = Math.min(...bars.map((b) => b.l));
  const hi = Math.max(...bars.map((b) => b.h));
  const first = bars[0].i;
  const step = W / Math.max(1, bars.length);
  const x = (i: number) => (i - first) * step + step / 2;
  const y = (p: number) => scaleY(p, lo, hi, H);
  const labels = candidate?.labels.filter((l) => l.index >= first) ?? [];
  const provisional = Object.values(snap.scales).map((s) => s.provisional).filter(Boolean);
  return (
    <figure className="surface-panel rounded-xl p-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-[300px] w-full" role="img"
        aria-label={`Price chart for ${snap.stream.symbol} ${snap.stream.timeframe} with ${labels.length} wave labels`}>
        {bars.map((b) => (
          <g key={b.i}>
            <line x1={x(b.i)} x2={x(b.i)} y1={y(b.h)} y2={y(b.l)} stroke="#5A564E" strokeWidth={1} />
            <rect x={x(b.i) - step * 0.3} width={Math.max(1, step * 0.6)} y={y(Math.max(b.o, b.c))}
              height={Math.max(1, Math.abs(y(b.o) - y(b.c)))} fill={b.c >= b.o ? '#7FD1A0' : '#F27979'} opacity={0.75} />
          </g>
        ))}
        {labels.length > 1 && (
          <polyline fill="none" stroke="#C9A65C" strokeWidth={2}
            points={labels.map((l) => `${x(l.index)},${y(l.price)}`).join(' ')} />
        )}
        {labels.map((l) => (
          <text key={l.pivot_id} x={x(l.index)} y={y(l.price) - 6} textAnchor="middle" fontSize={12} fill="#F1EFEA">{l.label}</text>
        ))}
        {provisional.map((p, k) => p && p.index >= first ? (
          <circle key={k} cx={x(p.index)} cy={y(p.price)} r={4} fill="none" stroke="#D9B970" strokeDasharray="2 2">
            <title>Provisional {p.kind} (not confirmed)</title>
          </circle>
        ) : null)}
      </svg>
      <figcaption className="mt-1 text-[11px] text-[#8F8A80]">
        Solid gold line: confirmed boundaries of the selected count. Dashed circles: provisional pivots (preview only). Last completed bar {fmtUtc(snap.source_end)}; basis {snap.time_basis}.
      </figcaption>
    </figure>
  );
}

// ---------------------------------------------------------------- analysis

function CandidateDetail({ c }: { c: EwCandidate }) {
  const counts = decisionCounts(c.findings);
  const tags = disputedTags(c);
  return (
    <div className="space-y-2">
      {isDisputedInterpretation(c) && (
        <p role="note" className="rounded border border-[#6B4A2A] bg-[#2A1E12] px-2 py-1 text-xs text-[#F2B279]">
          Disputed interpretation: unranked and not a valid confirmed count.{tags.length > 0 ? ` Source conflicts: ${tags.join(', ')}.` : ''}
        </p>
      )}
      <p className="text-sm text-[#F1EFEA]">{c.template} {c.name} · scale {c.scale} · stage {c.stage}/{c.expected_legs} · {c.lifecycle} · {c.certainty}</p>
      <p className="text-xs text-[#9A958B]">Pass {counts.PASS} · Fail {counts.FAIL} · Pending {counts.PENDING} · Disputed {counts.DISPUTED} · Source pages {c.pages}</p>
      <div className="overflow-x-auto">
        <table className="min-w-full">
          <caption className="sr-only">Rule findings</caption>
          <thead><tr><Th>Rule</Th><Th>Class</Th><Th>Decision</Th><Th>Reason</Th></tr></thead>
          <tbody>
            {c.findings.map((f, k) => (
              <tr key={`${f.rule_id}-${k}`} className="border-t border-[#1E1D1A]">
                <Td mono>{f.rule_id}</Td><Td>{f.evidence_class}</Td><Td>{f.decision}</Td>
                <td className="px-2 py-1.5 text-xs text-[#B5B0A6]">{f.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[#9A958B]">Children: {c.children.map((ch, k) => `${c.labels[k + 1]?.label ?? k + 1}=${ch ? ch.status : 'n/a'}${ch?.disputed?.length ? ' (disputed)' : ''}`).join(' · ')}</p>
      {c.degree && <p className="text-xs text-[#8F8A80]">Degree: relative scale {c.degree.scale} (ordinal {c.degree.relative_ordinal ?? '—'}); absolute Elliott degree not inferred.</p>}
      {c.research_setup && (
        <p className="text-xs text-[#8F8A80]">Research setup (simulation only, no order): {c.research_setup.outcome} · {c.research_setup.reason}</p>
      )}
      {c.invalidations.filter((i) => i.level !== null).length > 0 && (
        <p className="text-xs text-[#F2B279]">Invalidation: {c.invalidations.filter((i) => i.level !== null).map((i) => `${i.rule_id} ${i.side} ${i.level}`).join('; ')}</p>
      )}
    </div>
  );
}

function AnalysisView({ symbol, timeframe, profile, setTimeframe }: { symbol: string | null; timeframe: string; profile: EwProfile; setTimeframe: (tf: string) => void }) {
  const snap = useEwSnapshot(symbol, timeframe);
  const [selected, setSelected] = useState<string | null>(null);
  if (!symbol) return <DataStatePanel kind="empty" title="Choose an instrument" message="Open a symbol from the Scanner tab." />;
  const s = snap.data;
  const prof = s?.profiles[profile];
  const candidates = prof ? [prof.primary, ...prof.alternates].filter(Boolean) as EwCandidate[] : [];
  const current = candidates.find((c) => c.id === selected) ?? candidates[0] ?? null;
  return (
    <section aria-label="Instrument analysis" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-[#9A958B]">
        <span className="text-sm font-medium text-[#F1EFEA]">{symbol}</span>
        <label>Timeframe
          <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            {EW_TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
          </select>
        </label>
        {s && <span>Snapshot {s.snapshot_id.slice(0, 12)} · {s.source_kind} · knowledge {fmtUtc(s.knowledge_time)}</span>}
      </div>
      {snap.error && !s ? (
        <DataStatePanel kind={/404/.test(snap.error) ? 'empty' : errorKind(snap.error)} message={snap.error} onRetry={snap.refresh} />
      ) : snap.loading && !s ? (
        <DataStatePanel kind="loading" />
      ) : s && prof ? (
        <>
          <WaveChart snap={s} candidate={current} />
          <div className="surface-panel rounded-xl p-4 space-y-3">
            <p className="text-xs text-[#C9A65C]">{profileLabel(profile)} profile · {prof.status}{prof.search_limited ? ' · search limited' : ''}</p>
            <p className="text-sm text-[#D8D4CC]">{prof.summary}</p>
            {candidates.length > 0 && (
              <div role="tablist" aria-label="Counts" className="flex flex-wrap gap-1">
                {candidates.map((c, k) => (
                  <button key={c.id} type="button" role="tab" aria-selected={current?.id === c.id} onClick={() => setSelected(c.id)}
                    className={`rounded border px-2 py-1 text-xs cursor-pointer ${current?.id === c.id ? 'border-[#544A32] text-[#F1EFEA]' : 'border-[#2C2A24] text-[#9A958B]'}`}>
                    {k === 0 ? 'Primary' : `Alternate ${k}`}: {c.template}
                  </button>
                ))}
              </div>
            )}
            {current ? <CandidateDetail c={current} /> : <p className="text-xs text-[#9A958B]">{prof.status_reason}</p>}
          </div>
          {prof.disputed && prof.disputed.length > 0 && (
            <div className="surface-panel rounded-xl p-4" aria-label="Disputed interpretations">
              <p className="mb-2 text-xs text-[#F2B279]">Disputed interpretations (unranked; not valid counts)</p>
              <ul className="space-y-1 text-xs text-[#B5B0A6]">
                {prof.disputed.slice(0, 10).map((d) => (
                  <li key={d.id}>{d.template} {d.name} · scale {d.scale} · stage {d.stage}/{d.expected_legs} · {disputedTags(d).join(', ') || d.certainty}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="surface-panel rounded-xl p-4">
            <p className="mb-2 text-xs text-[#C9A65C]">Profile comparison (pairs only; never merged)</p>
            <ul className="space-y-1 text-xs text-[#B5B0A6]">
              {s.comparison.pairs.slice(0, 8).map((p, k) => <li key={k}>{p.class}: {p.explanation}</li>)}
              {s.comparison.pairs.length === 0 && <li>No pairs.</li>}
            </ul>
          </div>
        </>
      ) : <DataStatePanel kind="empty" />}
    </section>
  );
}

// ---------------------------------------------------------------- mtf

function MtfView({ symbol, profile }: { symbol: string | null; profile: EwProfile }) {
  const mtf = useEwMtf(symbol, profile);
  if (!symbol) return <DataStatePanel kind="empty" title="Choose an instrument" message="Open a symbol from the Scanner tab." />;
  if (mtf.error && !mtf.data) return <DataStatePanel kind={errorKind(mtf.error)} message={mtf.error} onRetry={mtf.refresh} />;
  if (!mtf.data) return <DataStatePanel kind="loading" />;
  return (
    <section aria-label="Multi-timeframe matrix" className="space-y-2">
      <div className="surface-panel overflow-x-auto rounded-xl">
        <table className="min-w-full">
          <caption className="sr-only">{symbol} multi-timeframe matrix, {profileLabel(profile)} profile</caption>
          <thead><tr><Th>TF</Th><Th>State</Th><Th>Count</Th><Th>Scale</Th><Th>Stage</Th><Th>First-leg direction</Th><Th>Alt.</Th><Th>Last bar</Th><Th>Freshness</Th><Th>Higher-frame links</Th></tr></thead>
          <tbody>
            {mtf.data.rows.map((r) => (
              <tr key={r.timeframe} className="border-t border-[#1E1D1A]">
                <Td>{r.timeframe}</Td>
                <Td><span title={r.reason ?? ''}>{stateText(r.state)}</span></Td>
                <Td>{r.count ? `${r.count} ${r.name ?? ''}` : '—'}</Td>
                <Td>{r.scale ?? '—'}</Td>
                <Td>{r.stage ?? '—'}</Td>
                <Td>{directionText(r.direction)}</Td>
                <Td>{r.alternates ?? '—'}</Td>
                <Td>{fmtUtc(r.last_completed_bar)}</Td>
                <Td>{r.stale === null || r.stale === undefined ? 'unknown' : r.stale ? 'stale' : 'fresh'}</Td>
                <Td>{(r.links ?? []).map((l) => `${l.higher_timeframe}: ${l.state}`).join(', ') || '—'}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <DataNotice>{mtf.data.note}</DataNotice>
    </section>
  );
}

// ---------------------------------------------------------------- trajectories

function TrajectoryView({ symbol, timeframe, profile }: { symbol: string | null; timeframe: string; profile: EwProfile }) {
  const snap = useEwSnapshot(symbol, timeframe);
  if (!symbol) return <DataStatePanel kind="empty" title="Choose an instrument" message="Open a symbol from the Scanner tab." />;
  if (snap.error && !snap.data) return <DataStatePanel kind={/404/.test(snap.error) ? 'empty' : errorKind(snap.error)} message={snap.error} />;
  if (!snap.data) return <DataStatePanel kind="loading" />;
  const scenarios = snap.data.profiles[profile]?.scenarios ?? [];
  const digits = snap.data.instrument.digits ?? null;
  if (scenarios.length === 0) return <DataStatePanel kind="empty" title="No scenarios" message="No eligible count produced a trajectory for this frame." />;
  return (
    <section aria-label="Trajectory explorer" className="grid grid-cols-1 gap-3 xl:grid-cols-3">
      {scenarios.map((s) => (
        <article key={s.scenario_id} className="surface-panel rounded-xl p-4 space-y-2 text-xs text-[#B5B0A6]">
          <header className="flex items-center justify-between">
            <span className="text-sm font-medium text-[#F1EFEA]">{s.role.replace('_', ' ')}</span>
            <span>{directionText(s.bias)} · {s.status}</span>
          </header>
          <p>{s.template} {s.name} ({s.scale}) · anchor {s.anchor.label} at {fmtLevel(s.anchor.price, digits)} ({fmtUtc(s.anchor.time)})</p>
          <p>Remaining sequence: {s.projected_sequence.join(' → ') || 'complete'}</p>
          {s.path.map((p) => (
            <div key={p.step}>
              <p className="text-[#D8D4CC]">Next leg {p.label}: {p.kind === 'TARGET_ZONES' ? `${p.zones.length} zone(s)` : 'direction only'} · {horizonText(p.horizon)}</p>
              <ul className="ml-3 list-disc">
                {p.zones.slice(0, 5).map((z) => (
                  <li key={z.evidence_id} className="font-mono">{z.row} × {z.ratio}: {z.low} – {z.high}</li>
                ))}
              </ul>
              {p.horizon.approx_time_min && <p>Approx. window {fmtUtc(p.horizon.approx_time_min)} – {fmtUtc(p.horizon.approx_time_max)} (closures not modelled)</p>}
            </div>
          ))}
          {s.channels.length > 0 && <p>Channels: {s.channels.map((c) => c.construction).join(', ')} (price vs bar index; no unique target date)</p>}
          <p>Confirm: {s.confirmation.map((c) => c.level !== null ? `${c.condition} ${c.side} ${c.level}` : c.condition).join('; ')}</p>
          <p className="text-[#F2B279]">Invalidate: {s.invalidation.filter((i) => i.level !== null).map((i) => `${i.rule_id} ${i.side} ${i.level}`).join('; ') || 'structural only'}</p>
          {s.partial_warnings.map((w, k) => <p key={k} className="text-[#D9B970]">Warning: {w.meaning}</p>)}
          <p className="text-[#8F8A80]">Revision {s.revision_digest.slice(0, 10)}</p>
        </article>
      ))}
    </section>
  );
}

// ---------------------------------------------------------------- alerts

function AlertsView({ onOpen }: { onOpen: (symbol: string, timeframe: string) => void }) {
  const [category, setCategory] = useState('');
  const [unread, setUnread] = useState(false);
  const [preview, setPreview] = useState(true);
  const [view, setView] = useState('active');
  const [priorityMax, setPriorityMax] = useState(3);
  const v = EW_ALERT_VIEWS.find((x) => x.value === view) ?? EW_ALERT_VIEWS[0];
  const feed = useEwAlerts({ category: category || undefined, unread_only: unread, include_preview: preview, limit: 200,
    state: v.state, active_only: v.active_only, priority_max: priorityMax < 3 ? priorityMax : undefined });
  const [note, setNote] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => {
    try { await fn(); feed.refresh(); } catch (e) { setNote(e instanceof Error ? e.message : 'Action failed.'); }
  };
  return (
    <section aria-label="Alerts centre" className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs text-[#9A958B]">
        <label>Category
          <select value={category} onChange={(e) => setCategory(e.target.value)} className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            <option value="">All</option>
            {EW_ALERT_CATEGORIES.map((c) => <option key={c} value={c}>{stateText(c)}</option>)}
          </select>
        </label>
        <label>View
          <select value={view} onChange={(e) => setView(e.target.value)} className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            {EW_ALERT_VIEWS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
          </select>
        </label>
        <label>Priority
          <select value={priorityMax} onChange={(e) => setPriorityMax(Number(e.target.value))} className="ml-2 rounded border border-[#2C2A24] bg-[#11110F] px-2 py-1 text-xs text-[#F1EFEA]">
            <option value={3}>All</option>
            <option value={2}>P1–P2</option>
            <option value={1}>P1 only</option>
          </select>
        </label>
        <label><input type="checkbox" checked={unread} onChange={(e) => setUnread(e.target.checked)} /> Unread only</label>
        <label><input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> Include preview alerts</label>
        <span>{feed.data ? `${feed.data.unread} unread` : ''}</span>
      </div>
      {note && <DataNotice>{note}</DataNotice>}
      {feed.error && !feed.data ? (
        <DataStatePanel kind={errorKind(feed.error)} message={feed.error} onRetry={feed.refresh} />
      ) : !feed.data ? <DataStatePanel kind="loading" /> : feed.data.items.length === 0 ? (
        <DataStatePanel kind="empty" title="No alerts" message={view === 'active' ? 'No active alerts. Conditions present at the first scan are recorded under the Baseline view and are not notified.' : undefined} />
      ) : (
        <ul className="space-y-2">
          {feed.data.items.map((a) => (
            <li key={a.id} className="surface-panel rounded-xl px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-[#F1EFEA]">{a.title}</span>
                <span className="rounded border border-[#2C2A24] px-1.5 text-[#9A958B]">{a.severity.toUpperCase()}</span>
                <span className="rounded border border-[#2C2A24] px-1.5 text-[#D8D4CC]" data-priority={a.priority ?? ''}>{priorityText(a.priority)}</span>
                <span className="text-[#9A958B]">{stateText(a.category)}</span>
                {a.preview && <span className="rounded border border-[#4A4232] px-1.5 text-[#D9B970]">PREVIEW (provisional)</span>}
                <span className="text-[#8F8A80]" data-alert-state={a.state}>{alertStateText(a.state)} · {a.created_at.slice(0, 16).replace('T', ' ')} UTC{a.repeat_count ? ` · repeated ${a.repeat_count}×` : ''}{a.expires_at && alertIsActionable(a.state) ? ` · expires ${a.expires_at.slice(0, 16).replace('T', ' ')} UTC` : ''}</span>
              </div>
              <p className="mt-1 text-[#B5B0A6]">{a.message}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {a.symbol && a.timeframe && (
                  <button type="button" onClick={() => onOpen(a.symbol as string, a.timeframe as string)} className="rounded border border-[#2C2A24] px-2 py-0.5 text-[#C9A65C] cursor-pointer">Open snapshot</button>
                )}
                {alertIsActionable(a.state) && (<>
                <button type="button" onClick={() => act(() => ewActions.alertAction('acknowledge', [a.id]))} className="rounded border border-[#2C2A24] px-2 py-0.5 text-[#D8D4CC] cursor-pointer">Acknowledge</button>
                <button type="button" onClick={() => act(() => ewActions.snooze([a.id], 60))} className="rounded border border-[#2C2A24] px-2 py-0.5 text-[#D8D4CC] cursor-pointer">Snooze 1h</button>
                <button type="button" onClick={() => act(() => ewActions.alertAction('resolve', [a.id]))} className="rounded border border-[#2C2A24] px-2 py-0.5 text-[#D8D4CC] cursor-pointer">Resolve</button>
                </>)}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- diagnostics

function DiagnosticsView() {
  const diag = useEwDiagnostics(true);
  if (diag.error && !diag.data) return <DataStatePanel kind={errorKind(diag.error)} message={diag.error} onRetry={diag.refresh} />;
  if (!diag.data) return <DataStatePanel kind="loading" />;
  const c = diag.data.coverage;
  const tiles: [string, number | string][] = [
    ['Discovered', c.total_discovered], ['Analysed', c.analysed], ['Waiting', c.waiting],
    ['Insufficient history', c.insufficient_history], ['Selection required', c.selection_required],
    ['Unavailable', c.unavailable], ['Excluded', c.excluded], ['Failed', c.failed], ['Stale streams', c.stale_streams],
    ['Coverage', fmtPct(c.coverage_pct)],
  ];
  return (
    <section aria-label="Coverage and diagnostics" className="space-y-3">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {tiles.map(([k, v]) => (
          <div key={k} className="surface-panel rounded-lg px-3 py-2">
            <dt className="text-[11px] text-[#8F8A80]">{k}</dt>
            <dd className="text-lg font-semibold text-[#F1EFEA]">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="surface-panel overflow-x-auto rounded-xl p-3">
          <p className="mb-1 text-xs text-[#C9A65C]">By category</p>
          <table className="min-w-full"><thead><tr><Th>Category</Th><Th>Total</Th><Th>Coverage</Th></tr></thead>
            <tbody>{Object.entries(c.by_category).map(([k, v]) => (
              <tr key={k} className="border-t border-[#1E1D1A]"><Td>{k}</Td><Td>{v.total ?? 0}</Td><Td>{fmtPct(v.coverage_pct as number | null)}</Td></tr>
            ))}</tbody></table>
        </div>
        <div className="surface-panel overflow-x-auto rounded-xl p-3">
          <p className="mb-1 text-xs text-[#C9A65C]">By timeframe</p>
          <table className="min-w-full"><thead><tr><Th>TF</Th><Th>Streams</Th><Th>Coverage</Th></tr></thead>
            <tbody>{Object.entries(c.by_timeframe).map(([k, v]) => (
              <tr key={k} className="border-t border-[#1E1D1A]"><Td>{k}</Td><Td>{v.total ?? 0}</Td><Td>{fmtPct(v.coverage_pct as number | null)}</Td></tr>
            ))}</tbody></table>
        </div>
      </div>
      <div className="surface-panel rounded-xl p-3 text-xs text-[#B5B0A6]">
        <p className="mb-1 text-[#C9A65C]">Symbol mapping conflicts (reported, never merged)</p>
        {Object.keys(c.alias_conflicts ?? {}).length === 0 ? <p>None detected.</p> : (
          <ul>{Object.entries(c.alias_conflicts).map(([k, v]) => <li key={k}>{v.join(', ')}</li>)}</ul>
        )}
      </div>
      <div className="surface-panel rounded-xl p-3 text-xs text-[#B5B0A6]">
        <p className="mb-1 text-[#C9A65C]">Streams needing attention</p>
        {diag.data.problem_streams.length === 0 ? <p>None.</p> : (
          <ul className="max-h-60 overflow-y-auto">{diag.data.problem_streams.map((s) => <li key={s.stream_key}>{s.stream_key}: {stateText(s.state)}{s.reason ? ` — ${s.reason}` : ''}</li>)}</ul>
        )}
      </div>
      <div className="surface-panel rounded-xl p-3 text-xs text-[#B5B0A6]">
        <p className="mb-1 text-[#C9A65C]">Recent universe events</p>
        <ul className="max-h-48 overflow-y-auto">{diag.data.instrument_events.slice(0, 30).map((e, k) => <li key={k}>{e.created_at.slice(0, 16)} {e.symbol}: {e.event}</li>)}</ul>
      </div>
      <DataNotice>Known limitations: {diag.data.limitations.join(' ')}</DataNotice>
    </section>
  );
}

// ---------------------------------------------------------------- page

export function ElliottWavePage() {
  const [tab, setTab] = useState<Tab>('scanner');
  const [profile, setProfile] = useState<EwProfile>('CLASSIC_PROFILE');
  const [symbol, setSymbol] = useState<string | null>(null);
  const [timeframe, setTimeframe] = useState<string>('H1');
  const mock = getRuntimeApiConfig().dataMode === 'mock';
  const open = useMemo(() => (sym: string, tf: string) => { setSymbol(sym); setTimeframe(tf); setTab('analysis'); }, []);

  return (
    <div className="space-y-5">
      <SectionHeader
        meta="Analysis only · No orders · Evidence scores are not probabilities"
        title="Elliott Wave Intelligence"
        subtitle="Universal MT5 scanner with Classic and Modern profiles, multi-timeframe alignment, trajectories and alerts."
        action={
          <SegmentedControl ariaLabel="Profile" value={profile} onChange={setProfile}
            options={[{ value: 'CLASSIC_PROFILE', label: 'Classic' }, { value: 'MODERN_PROFILE', label: 'Modern' }]} />
        }
      />
      {mock ? (
        <DataStatePanel kind="unavailable" title="Live backend required"
          message="Elliott Wave analysis uses only real broker data. Switch the data mode to live in Settings; nothing is simulated here." />
      ) : (
        <>
          <StatusStrip />
          {/* Phase 6: six tabs are ~480 px wide; scroll them inside the viewport on phones (390 px) instead of widening the page. */}
          <div className="max-w-full overflow-x-auto" data-testid="ew-tabs-scroll">
            <SegmentedControl ariaLabel="Elliott Wave views" value={tab} onChange={setTab} options={TABS} />
          </div>
          {tab === 'scanner' && <ScannerView profile={profile} onOpen={open} />}
          {tab === 'analysis' && <AnalysisView symbol={symbol} timeframe={timeframe} profile={profile} setTimeframe={setTimeframe} />}
          {tab === 'mtf' && <MtfView symbol={symbol} profile={profile} />}
          {tab === 'trajectory' && <TrajectoryView symbol={symbol} timeframe={timeframe} profile={profile} />}
          {tab === 'alerts' && <AlertsView onOpen={open} />}
          {tab === 'diagnostics' && <DiagnosticsView />}
        </>
      )}
    </div>
  );
}

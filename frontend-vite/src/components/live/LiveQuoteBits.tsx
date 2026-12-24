import type { LiveQuoteView } from '../../lib/api/mappers';
import { formatAge, formatQuotePrice } from '../../lib/api/mappers';
import { SYMBOL_MAP } from '../../lib/api/symbols';
import { DataBadge, DataStatePanel } from '../ui/Primitives';

/** Badge describing a live quote's freshness. */
export function QuoteFreshnessBadge({ quote }: { quote: LiveQuoteView }) {
  if (quote.freshness === 'fresh') {
    return <DataBadge kind="live" title={`Last MT5 tick ${formatAge(quote.ageSeconds)}`} />;
  }
  if (quote.freshness === 'stale') {
    return (
      <DataBadge
        kind="stale"
        label={`Stale · ${formatAge(quote.ageSeconds)}`}
        title="Older than the freshness limit. The market may be closed or MT5 disconnected."
      />
    );
  }
  return <DataBadge kind="unavailable" label="No quote" title={quote.error ?? 'No MT5 quote received yet.'} />;
}

export const NOT_FROM_QUOTES =
  'Not available from MT5 quotes: change vs prior close, VWAP, volume and order-flow delta need data the broker feed does not provide.';

interface LiveQuoteCardsProps {
  quotes: LiveQuoteView[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onOpen: (symbol: LiveQuoteView['symbol']) => void;
}

/** Live MT5 quote cards in the dashboard's card style. */
export function LiveQuoteCards({ quotes, loading, error, onRetry, onOpen }: LiveQuoteCardsProps) {
  if (error && quotes.every((q) => q.bid === null)) {
    return <DataStatePanel kind="error" message={error} onRetry={onRetry} compact />;
  }
  if (loading) {
    return <DataStatePanel kind="loading" message="Fetching live MT5 quotes." compact />;
  }

  return (
    <section aria-label="Live MT5 quotes" className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {quotes.map((q) => (
        <button
          key={q.symbol}
          type="button"
          onClick={() => onOpen(q.symbol)}
          className="surface-panel group rounded-xl p-4 text-left transition-colors duration-150 hover:border-[#3A362C] hover:bg-[#171714] cursor-pointer"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-xs text-[#8F8A80]">
                <span className="font-semibold text-[#E2C27E]">{q.symbol}</span>
                <span aria-hidden="true">·</span>
                <span className="truncate">{SYMBOL_MAP[q.symbol].label}</span>
              </div>
              <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
                <span className="font-mono text-2xl font-semibold tabular-nums text-[#F1EFEA]">
                  {formatQuotePrice(q.mid, q.digits === null ? null : q.digits + 1)}
                </span>
                <span className="text-xs text-[#847F75]">mid</span>
              </div>
            </div>
            <QuoteFreshnessBadge quote={q} />
          </div>
          <div className="mt-3.5 grid grid-cols-3 gap-2 border-t border-[#22211E] pt-3 text-xs">
            <div>
              <span className="text-[#78736A]">Bid / Ask</span>
              <p className="mt-0.5 font-mono tabular-nums text-[#D8D3C8] whitespace-nowrap">
                {formatQuotePrice(q.bid, q.digits)} / {formatQuotePrice(q.ask, q.digits)}
              </p>
            </div>
            <div>
              <span className="text-[#78736A]">Spread</span>
              <p className="mt-0.5 font-mono tabular-nums text-[#D8D3C8]">{formatQuotePrice(q.spread, q.digits)}</p>
            </div>
            <div className="text-right">
              <span className="text-[#78736A]">Last tick</span>
              <p className="mt-0.5 font-mono tabular-nums text-[#D8D3C8]">{formatAge(q.ageSeconds)}</p>
            </div>
          </div>
        </button>
      ))}
    </section>
  );
}

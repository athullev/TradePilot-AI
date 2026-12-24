import type { IndexSymbol } from '../../types/trading';

/**
 * Single source of truth for symbol names.
 *
 * The dashboard shows NAS100 / US30. The MT5 broker symbols polled by the
 * backend are USTEC / US30, stored as the canonical NASDAQ_CFD / US30_CFD.
 * These are CFDs: never the NQ / YM futures contracts.
 */
export interface SymbolMapping {
  display: IndexSymbol;
  brokerSymbol: 'USTEC' | 'US30';
  canonicalSymbol: 'NASDAQ_CFD' | 'US30_CFD';
  label: string;
}

export const SYMBOL_MAP: Record<IndexSymbol, SymbolMapping> = {
  NAS100: {
    display: 'NAS100',
    brokerSymbol: 'USTEC',
    canonicalSymbol: 'NASDAQ_CFD',
    label: 'Nasdaq 100 CFD (MT5: USTEC)',
  },
  US30: {
    display: 'US30',
    brokerSymbol: 'US30',
    canonicalSymbol: 'US30_CFD',
    label: 'Dow Jones 30 CFD (MT5: US30)',
  },
};

export const DISPLAY_SYMBOLS: IndexSymbol[] = ['NAS100', 'US30'];

export function brokerSymbolFor(symbol: IndexSymbol): SymbolMapping['brokerSymbol'] {
  return SYMBOL_MAP[symbol].brokerSymbol;
}

/** Map a backend symbol (broker or canonical) to the display symbol. */
export function displaySymbolFor(backendSymbol: string): IndexSymbol | null {
  const value = backendSymbol.trim().toUpperCase();
  switch (value) {
    case 'USTEC':
    case 'USTECH100M':
    case 'NASDAQ_CFD':
      return 'NAS100';
    case 'US30':
    case 'US30M':
    case 'US30_CFD':
      return 'US30';
    default:
      return null;
  }
}

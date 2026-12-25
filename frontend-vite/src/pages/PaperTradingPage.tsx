import { useMemo, useState, type FormEvent } from 'react';
import {
  CONTRACT_SPECS,
  MOCK_PAPER_HISTORY,
  MOCK_PAPER_POSITIONS,
} from '../lib/api/mockData';
import type {
  ContractSpecId,
  PaperOrderHistoryItem,
  PaperPosition,
} from '../types/trading';
import {
  calculateUnrealizedPnl,
  formatCurrency,
  formatPrice,
  validatePaperOrder,
} from '../utils/tradingMath';
import { DataBadge, SectionHeader } from '../components/ui/Primitives';
import { getRuntimeApiConfig } from '../lib/api/config';

export function PaperTradingPage() {
  const mockMode = getRuntimeApiConfig().dataMode === 'mock';
  // Sample positions appear only in mock mode; live mode starts empty.
  const [positions, setPositions] = useState<PaperPosition[]>(() => (mockMode ? MOCK_PAPER_POSITIONS : []));
  const [history, setHistory] = useState<PaperOrderHistoryItem[]>(() => (mockMode ? MOCK_PAPER_HISTORY : []));

  const [symbol, setSymbol] = useState<ContractSpecId>('MNQ');
  const [side, setSide] = useState<'LONG' | 'SHORT'>('LONG');
  const [orderType, setOrderType] = useState<'Market' | 'Limit'>('Limit');
  const [contracts, setContracts] = useState('2');
  const [entryPrice, setEntryPrice] = useState(String(CONTRACT_SPECS.MNQ.referencePrice));
  const [stopLoss, setStopLoss] = useState('21388');
  const [takeProfit, setTakeProfit] = useState('21495');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const handleSymbolChange = (next: ContractSpecId) => {
    setSymbol(next);
    const ref = CONTRACT_SPECS[next].referencePrice;
    setEntryPrice(String(ref));
    setStopLoss(String(next.includes('M') && next === 'MYM' ? ref - 60 : ref - 40));
    setTakeProfit(String(next === 'MYM' || next === 'YM' ? ref + 100 : ref + 65));
    setError('');
  };

  const totalUnrealized = useMemo(
    () => positions.reduce((sum, pos) => sum + calculateUnrealizedPnl(pos), 0),
    [positions],
  );
  const totalRealized = useMemo(
    () => history.reduce((sum, h) => sum + h.realizedPnl, 0),
    [history],
  );

  const handleSubmitOrder = (e: FormEvent) => {
    e.preventDefault();
    const qty = Number(contracts);
    const price = Number(entryPrice);
    const sl = stopLoss.trim() ? Number(stopLoss) : null;
    const tp = takeProfit.trim() ? Number(takeProfit) : null;

    const validationError = validatePaperOrder({
      symbol,
      side,
      orderType,
      contracts: qty,
      entryPrice: price,
      stopLoss: sl,
      takeProfit: tp,
    });
    if (validationError) {
      setError(validationError);
      setNotice('');
      return;
    }

    setError('');
    const newPosition: PaperPosition = {
      id: `POS-${Math.floor(300 + Math.random() * 699)}`,
      symbol,
      side,
      contracts: qty,
      orderType,
      entryPrice: price,
      markPrice: CONTRACT_SPECS[symbol].referencePrice,
      stopLoss: sl,
      takeProfit: tp,
      openedAt: 'Just now',
    };
    setPositions((prev) => [newPosition, ...prev]);
    setNotice(`Simulated ${side} ${qty} ${symbol} ${orderType.toLowerCase()} order logged locally.`);
  };

  const handleClosePosition = (pos: PaperPosition) => {
    const realizedPnl = calculateUnrealizedPnl(pos);
    setPositions((prev) => prev.filter((p) => p.id !== pos.id));
    setHistory((prev) => [
      {
        id: `PH-${Math.floor(200 + Math.random() * 799)}`,
        symbol: pos.symbol,
        side: pos.side,
        contracts: pos.contracts,
        entryPrice: pos.entryPrice,
        exitPrice: pos.markPrice,
        realizedPnl,
        closedAt: 'Just now',
        reason: 'Manual Close',
      },
      ...prev,
    ]);
    setNotice(`Closed simulated ${pos.symbol} position (${formatCurrency(realizedPnl, true)}).`);
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Paper Simulation Only · No Real-Money Execution"
        title="Paper Trading"
        subtitle="Test NASDAQ and US30 entries locally using simulated balances and mock mark prices."
        action={<DataBadge kind="simulated" label="Simulation only" />}
      />

      <div className="rounded-xl border border-[#3A3630] bg-[#151412] px-4 py-3 text-xs leading-relaxed text-[#B5B0A6]">
        <span className="font-semibold text-[#F1EFEA]">Virtual paper trading in this browser only.</span>{' '}
        Orders use virtual capital, are kept in this page's memory, and are never sent to MT5 or any broker.
        TradePilot cannot place real orders. Mark prices are static futures reference values, not live
        prices: live MT5 quotes are CFD prices and are deliberately not used as futures prices.
      </div>

      {/* Account Summary Strip */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Open Simulated Positions</p>
          <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F1EFEA]">
            {positions.length}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Local sandbox state</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Unrealized Paper P&amp;L</p>
          <p
            className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${
              totalUnrealized >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
            }`}
          >
            {formatCurrency(totalUnrealized, true)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Against mock mark prices</p>
        </div>
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Session Realized P&amp;L</p>
          <p
            className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${
              totalRealized >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
            }`}
          >
            {formatCurrency(totalRealized, true)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">{history.length} closed trades</p>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        {/* Simulated Order Ticket */}
        <form onSubmit={handleSubmitOrder} className="surface-panel rounded-xl p-5 space-y-4 h-fit">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Simulated Order Ticket</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Paper sandbox only — no broker or live funds connected.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-1 rounded-lg border border-[#262522] bg-[#11110F] p-1">
            <button
              type="button"
              onClick={() => setSide('LONG')}
              className={`rounded-md py-1.5 text-xs font-semibold cursor-pointer transition-colors ${
                side === 'LONG' ? 'bg-[#193529] text-[#4ADEA8]' : 'text-[#8F8A80]'
              }`}
            >
              Long / Buy
            </button>
            <button
              type="button"
              onClick={() => setSide('SHORT')}
              className={`rounded-md py-1.5 text-xs font-semibold cursor-pointer transition-colors ${
                side === 'SHORT' ? 'bg-[#361C1C] text-[#F27979]' : 'text-[#8F8A80]'
              }`}
            >
              Short / Sell
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label htmlFor="paper-symbol" className="block text-xs text-[#9A958B]">
                Contract
              </label>
              <select
                id="paper-symbol"
                value={symbol}
                onChange={(e) => handleSymbolChange(e.target.value as ContractSpecId)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                {Object.values(CONTRACT_SPECS).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.symbol}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="paper-type" className="block text-xs text-[#9A958B]">
                Order Type
              </label>
              <select
                id="paper-type"
                value={orderType}
                onChange={(e) => setOrderType(e.target.value as 'Market' | 'Limit')}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="Limit">Limit</option>
                <option value="Market">Market</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label htmlFor="paper-qty" className="block text-xs text-[#9A958B]">
                Contracts
              </label>
              <input
                id="paper-qty"
                type="number"
                min={1}
                max={50}
                value={contracts}
                onChange={(e) => setContracts(e.target.value)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="paper-entry" className="block text-xs text-[#9A958B]">
                Entry Price
              </label>
              <input
                id="paper-entry"
                type="number"
                step="any"
                value={entryPrice}
                onChange={(e) => setEntryPrice(e.target.value)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label htmlFor="paper-sl" className="block text-xs text-[#9A958B]">
                Stop Loss
              </label>
              <input
                id="paper-sl"
                type="number"
                step="any"
                value={stopLoss}
                onChange={(e) => setStopLoss(e.target.value)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="paper-tp" className="block text-xs text-[#9A958B]">
                Take Profit
              </label>
              <input
                id="paper-tp"
                type="number"
                step="any"
                value={takeProfit}
                onChange={(e) => setTakeProfit(e.target.value)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <p className="text-xs text-[#F27979]" role="alert">
              {error}
            </p>
          )}
          {notice && (
            <p className="text-xs text-[#4ADEA8]" role="status">
              {notice}
            </p>
          )}

          <button
            type="submit"
            className={`w-full rounded-lg px-4 py-2.5 text-xs font-semibold transition-colors cursor-pointer ${
              side === 'LONG'
                ? 'bg-[#E2C27E] text-[#11100C] hover:bg-[#ECD195]'
                : 'bg-[#D95E5E] text-[#140B0B] hover:bg-[#E57373]'
            }`}
          >
            Submit Simulated {side} Order
          </button>
        </form>

        {/* Positions & History */}
        <div className="space-y-5 xl:col-span-2">
          <section className="surface-panel rounded-xl overflow-hidden">
            <div className="border-b border-[#22211E] px-5 py-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#F1EFEA]">Open Paper Positions</h2>
              <span className="text-xs text-[#7D786E]">Mock mark prices</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#22211E] bg-[#11110F] text-[#7F7A70]">
                    <th className="py-3 pl-5 pr-3 text-left font-medium">Contract</th>
                    <th className="py-3 px-3 text-left font-medium">Side</th>
                    <th className="py-3 px-3 text-right font-medium">Qty</th>
                    <th className="py-3 px-3 text-right font-medium">Entry</th>
                    <th className="py-3 px-3 text-right font-medium">Mark</th>
                    <th className="py-3 px-3 text-right font-medium">Unrealized</th>
                    <th className="py-3 pl-3 pr-5 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1F1E1B] font-mono tabular-nums">
                  {positions.map((pos) => {
                    const uPnl = calculateUnrealizedPnl(pos);
                    const dec = pos.symbol === 'MYM' || pos.symbol === 'YM' ? 0 : 2;
                    return (
                      <tr key={pos.id} className="hover:bg-[#171614]">
                        <td className="py-3.5 pl-5 pr-3 font-semibold text-[#F1EFEA]">
                          {pos.symbol}
                          <span className="ml-1.5 font-sans text-[11px] font-normal text-[#7D786E]">
                            {pos.orderType}
                          </span>
                        </td>
                        <td
                          className={`py-3.5 px-3 font-semibold ${
                            pos.side === 'LONG' ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                          }`}
                        >
                          {pos.side}
                        </td>
                        <td className="py-3.5 px-3 text-right text-[#D8D3C8]">{pos.contracts}</td>
                        <td className="py-3.5 px-3 text-right text-[#B5B0A6]">
                          {formatPrice(pos.entryPrice, dec)}
                        </td>
                        <td className="py-3.5 px-3 text-right text-[#F1EFEA]">
                          {formatPrice(pos.markPrice, dec)}
                        </td>
                        <td
                          className={`py-3.5 px-3 text-right font-semibold ${
                            uPnl >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                          }`}
                        >
                          {formatCurrency(uPnl, true)}
                        </td>
                        <td className="py-3.5 pl-3 pr-5 text-right font-sans">
                          <button
                            type="button"
                            onClick={() => handleClosePosition(pos)}
                            className="rounded-md border border-[#2C2A24] bg-[#191815] px-2.5 py-1 text-xs font-medium text-[#D8D3C8] hover:border-[#4A2D2D] hover:text-[#F27979] cursor-pointer"
                          >
                            Close
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {positions.length === 0 && (
                    <tr>
                      <td colSpan={7} className="py-8 text-center font-sans text-xs text-[#847F75]">
                        No open simulated positions. Submit an order using the ticket.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="surface-panel rounded-xl overflow-hidden">
            <div className="border-b border-[#22211E] px-5 py-4">
              <h2 className="text-sm font-semibold text-[#F1EFEA]">Closed Paper History</h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#22211E] bg-[#11110F] text-[#7F7A70]">
                    <th className="py-3 pl-5 pr-3 text-left font-medium">Contract</th>
                    <th className="py-3 px-3 text-left font-medium">Side</th>
                    <th className="py-3 px-3 text-right font-medium">Entry → Exit</th>
                    <th className="py-3 px-3 text-right font-medium">Realized P&amp;L</th>
                    <th className="py-3 pl-3 pr-5 text-right font-medium">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1F1E1B] font-mono tabular-nums">
                  {history.map((item) => {
                    const dec = item.symbol === 'MYM' || item.symbol === 'YM' ? 0 : 2;
                    return (
                      <tr key={item.id}>
                        <td className="py-3 pl-5 pr-3 text-[#F1EFEA]">
                          {item.symbol} × {item.contracts}
                        </td>
                        <td
                          className={`py-3 px-3 ${
                            item.side === 'LONG' ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                          }`}
                        >
                          {item.side}
                        </td>
                        <td className="py-3 px-3 text-right text-[#B5B0A6]">
                          {formatPrice(item.entryPrice, dec)} → {formatPrice(item.exitPrice, dec)}
                        </td>
                        <td
                          className={`py-3 px-3 text-right font-semibold ${
                            item.realizedPnl >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
                          }`}
                        >
                          {formatCurrency(item.realizedPnl, true)}
                        </td>
                        <td className="py-3 pl-3 pr-5 text-right font-sans text-[#8F8A80]">
                          {item.reason} · {item.closedAt}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

import { useMemo, useState } from 'react';
import { CONTRACT_SPECS, MOCK_RISK_CONFIG } from '../lib/api/mockData';
import type { ContractSpecId, RiskConfig } from '../types/trading';
import {
  calculateDailyLossUtilization,
  calculatePositionSize,
  formatCurrency,
} from '../utils/tradingMath';
import { DataBadge, SectionHeader } from '../components/ui/Primitives';
import { ExecutionPanel } from '../components/platform/PlatformPanels';
import { getRuntimeApiConfig } from '../lib/api/config';

export function RiskManagementPage() {
  const [config, setConfig] = useState<RiskConfig>(MOCK_RISK_CONFIG);
  const [contractId, setContractId] = useState<ContractSpecId>('MNQ');
  const [riskPct, setRiskPct] = useState(0.75);
  const [stopLossPoints, setStopLossPoints] = useState(32);

  const sizing = useMemo(
    () =>
      calculatePositionSize({
        accountBalance: config.accountBalance,
        riskPct,
        stopLossPoints,
        contractId,
      }),
    [config.accountBalance, riskPct, stopLossPoints, contractId],
  );

  const lossStatus = useMemo(
    () =>
      calculateDailyLossUtilization(
        config.accountBalance,
        config.dailyLossLimitPct,
        config.currentDailyPnl,
      ),
    [config.accountBalance, config.dailyLossLimitPct, config.currentDailyPnl],
  );

  const spec = CONTRACT_SPECS[contractId];

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Local calculator · CME futures contract specs"
        title="Risk Management"
        subtitle="Control daily drawdown limits and compute futures contract sizing for NQ, MNQ, YM, and MYM."
        action={<DataBadge kind="simulated" label="Sample account values" />}
      />

      {getRuntimeApiConfig().dataMode === 'live' && <ExecutionPanel />}

      <p className="rounded-md border border-[#22211E] bg-[#11110F] px-3 py-2 text-[11px] leading-relaxed text-[#8F8A80]">
        Calculations run in this browser only. The starting account balance, daily P&amp;L and trade counts are
        sample values for you to edit; they are not read from any account. Contract specifications are for CME
        futures (NQ, MNQ, YM, MYM), not the USTEC / US30 CFDs, whose contract sizes depend on your broker.
      </p>

      {/* Guardrails Overview */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Simulated Account Balance</p>
          <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F1EFEA]">
            {formatCurrency(config.accountBalance)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">Paper equity base</p>
        </div>

        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Daily Loss Limit</p>
          <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#E2C27E]">
            {formatCurrency(lossStatus.limitDollars)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">
            {config.dailyLossLimitPct.toFixed(1)}% of account equity
          </p>
        </div>

        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Session P&amp;L</p>
          <p
            className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${
              config.currentDailyPnl >= 0 ? 'text-[#4ADEA8]' : 'text-[#F27979]'
            }`}
          >
            {formatCurrency(config.currentDailyPnl, true)}
          </p>
          <p className="mt-1 text-xs text-[#78736A]">
            {lossStatus.utilizationPct}% of daily limit used
          </p>
        </div>

        <div className="surface-panel rounded-xl p-4">
          <p className="text-xs text-[#847F75]">Daily Trades Quota</p>
          <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F1EFEA]">
            {config.tradesTakenToday} / {config.maxDailyTrades}
          </p>
          <p className="mt-1 text-xs text-[#4ADEA8]">
            {Math.max(0, config.maxDailyTrades - config.tradesTakenToday)} remaining
          </p>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {/* Interactive Position Size Calculator */}
        <section className="surface-panel rounded-xl p-5 space-y-5">
          <div>
            <h2 className="text-base font-semibold text-[#F1EFEA]">Position Size Calculator</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Calculates rounded-down whole contract sizing based on exact point value.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label htmlFor="risk-contract" className="block text-xs text-[#9A958B]">
                Contract
              </label>
              <select
                id="risk-contract"
                value={contractId}
                onChange={(e) => setContractId(e.target.value as ContractSpecId)}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                {Object.values(CONTRACT_SPECS).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.symbol} — {s.name} (${s.pointValue}/pt)
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="risk-balance" className="block text-xs text-[#9A958B]">
                Account Equity ($)
              </label>
              <input
                id="risk-balance"
                type="number"
                min={1000}
                step={500}
                value={config.accountBalance}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    accountBalance: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="risk-pct" className="flex justify-between text-xs text-[#9A958B]">
                <span>Risk Per Trade (%)</span>
                <span className="font-mono text-[#E2C27E]">{riskPct.toFixed(2)}%</span>
              </label>
              <input
                id="risk-pct"
                type="number"
                min={0.1}
                max={5}
                step={0.05}
                value={riskPct}
                onChange={(e) => setRiskPct(Math.max(0.1, Number(e.target.value) || 0.1))}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="risk-stop" className="flex justify-between text-xs text-[#9A958B]">
                <span>Stop Distance (points)</span>
                <span className="font-mono text-[#E2C27E]">{stopLossPoints} pts</span>
              </label>
              <input
                id="risk-stop"
                type="number"
                min={1}
                max={500}
                step={1}
                value={stopLossPoints}
                onChange={(e) => setStopLossPoints(Math.max(1, Number(e.target.value) || 1))}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>
          </div>

          <div className="rounded-xl border border-[#2E2A20] bg-[#191712] p-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div>
              <p className="text-[11px] text-[#8F8A80]">Recommended Size</p>
              <p
                className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#E2C27E]"
                data-testid="recommended-contracts"
              >
                {sizing.recommendedContracts} {spec.id}
              </p>
            </div>
            <div>
              <p className="text-[11px] text-[#8F8A80]">Risk Budget</p>
              <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-[#F1EFEA]">
                {formatCurrency(sizing.dollarRiskBudget)}
              </p>
            </div>
            <div>
              <p className="text-[11px] text-[#8F8A80]">Risk / Contract</p>
              <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-[#F1EFEA]">
                {formatCurrency(sizing.riskPerContract)}
              </p>
            </div>
            <div>
              <p className="text-[11px] text-[#8F8A80]">Actual Risk</p>
              <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-[#4ADEA8]">
                {formatCurrency(sizing.actualDollarRisk)}
              </p>
            </div>
          </div>
        </section>

        {/* Daily Drawdown Meter & Rules */}
        <section className="surface-panel rounded-xl p-5 space-y-5">
          <div>
            <h2 className="text-base font-semibold text-[#F1EFEA]">Daily Risk Controls</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Prototype limits synced to local state for discipline review.
            </p>
          </div>

          <div className="space-y-2">
            <div className="flex justify-between text-xs">
              <span className="text-[#9A958B]">Daily Drawdown Consumption</span>
              <span className="font-mono tabular-nums text-[#ECE8DF]">
                {lossStatus.utilizationPct}% used
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#24231F]">
              <div
                className="h-full rounded-full bg-[#4ADEA8] transition-all"
                style={{ width: `${Math.max(2, lossStatus.utilizationPct)}%` }}
              />
            </div>
            <div className="flex justify-between text-[11px] font-mono tabular-nums text-[#78736A]">
              <span>Remaining {formatCurrency(lossStatus.remainingDollars)}</span>
              <span>Max Loss {formatCurrency(lossStatus.limitDollars)}</span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 border-t border-[#22211E] pt-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label htmlFor="daily-limit-pct" className="block text-xs text-[#9A958B]">
                Daily Loss Limit (%)
              </label>
              <input
                id="daily-limit-pct"
                type="number"
                min={0.5}
                max={10}
                step={0.25}
                value={config.dailyLossLimitPct}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    dailyLossLimitPct: Math.max(0.5, Number(e.target.value) || 0.5),
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="max-daily-trades" className="block text-xs text-[#9A958B]">
                Max Daily Trades
              </label>
              <input
                id="max-daily-trades"
                type="number"
                min={1}
                max={25}
                step={1}
                value={config.maxDailyTrades}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    maxDailyTrades: Math.max(1, Number(e.target.value) || 1),
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm tabular-nums text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>
          </div>

          <div className="border-t border-[#22211E] pt-4 space-y-2 text-xs text-[#A29D93]">
            <p className="font-semibold text-[#D8D3C8]">Contract Specifications Reference</p>
            <div className="grid grid-cols-2 gap-2 font-mono tabular-nums text-[11px]">
              {Object.values(CONTRACT_SPECS).map((s) => (
                <div
                  key={s.id}
                  className="flex items-center justify-between rounded-md border border-[#24231F] bg-[#11110F] px-3 py-2"
                >
                  <span className="text-[#E2C27E]">{s.symbol}</span>
                  <span className="text-[#B5B0A6]">${s.pointValue}/pt · Tick ${s.tickValue}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

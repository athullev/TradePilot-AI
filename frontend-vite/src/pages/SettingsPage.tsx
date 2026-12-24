import { useEffect, useState, type FormEvent } from 'react';
import { FASTAPI_ENDPOINTS } from '../lib/api/config';
import type { ChartTimeframe, IndexSymbol, TerminalSettings } from '../types/trading';
import { SectionHeader } from '../components/ui/Primitives';

interface SettingsPageProps {
  settings: TerminalSettings;
  onSave: (next: TerminalSettings) => void;
  onResetDefaults: () => void;
}

export function SettingsPage({ settings, onSave, onResetDefaults }: SettingsPageProps) {
  const [draft, setDraft] = useState<TerminalSettings>(settings);
  const [savedNotice, setSavedNotice] = useState('');

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSave(draft);
    setSavedNotice('Settings saved locally to browser storage.');
    setTimeout(() => setSavedNotice(''), 3000);
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        meta="Workspace Configuration · FastAPI Ready"
        title="Settings"
        subtitle="Configure default index preferences and prepare the FastAPI backend integration URL."
      />

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <div className="surface-panel rounded-xl p-5 space-y-5 xl:col-span-2">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Backend API Adapter</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Keep Mock Mode enabled until your FastAPI service is running and CORS-configured.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label htmlFor="settings-mode" className="block text-xs text-[#9A958B]">
                Data Source Mode
              </label>
              <select
                id="settings-mode"
                value={draft.dataMode}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    dataMode: e.target.value as 'mock' | 'fastapi',
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="mock">Mock Prototype Data (Default)</option>
                <option value="fastapi">FastAPI Backend Endpoint (Future)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="settings-url" className="block text-xs text-[#9A958B]">
                FastAPI Base URL
              </label>
              <input
                id="settings-url"
                type="url"
                value={draft.apiBaseUrl}
                onChange={(e) => setDraft((prev) => ({ ...prev, apiBaseUrl: e.target.value }))}
                placeholder="http://127.0.0.1:8000"
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>
          </div>

          <div className="border-t border-[#22211E] pt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label htmlFor="settings-account" className="block text-xs text-[#9A958B]">
                Workspace Account Label
              </label>
              <input
                id="settings-account"
                type="text"
                value={draft.accountLabel}
                onChange={(e) => setDraft((prev) => ({ ...prev, accountLabel: e.target.value }))}
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 font-mono text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="settings-tz" className="block text-xs text-[#9A958B]">
                Display Timezone
              </label>
              <select
                id="settings-tz"
                value={draft.timezone}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    timezone: e.target.value as TerminalSettings['timezone'],
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="UTC">UTC</option>
                <option value="EST">EST (New York)</option>
                <option value="GMT">GMT (London)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="settings-sym" className="block text-xs text-[#9A958B]">
                Default Chart Instrument
              </label>
              <select
                id="settings-sym"
                value={draft.defaultSymbol}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    defaultSymbol: e.target.value as IndexSymbol,
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="NAS100">NAS100</option>
                <option value="US30">US30</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="settings-tf" className="block text-xs text-[#9A958B]">
                Default Chart Timeframe
              </label>
              <select
                id="settings-tf"
                value={draft.defaultTimeframe}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    defaultTimeframe: e.target.value as ChartTimeframe,
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="1m">1m</option>
                <option value="5m">5m</option>
                <option value="15m">15m</option>
                <option value="1H">1H</option>
                <option value="4H">4H</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#22211E] pt-4">
            <div className="text-xs text-[#4ADEA8]" role="status">
              {savedNotice}
            </div>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  onResetDefaults();
                  setSavedNotice('Defaults restored.');
                }}
                className="rounded-lg border border-[#2C2A24] bg-[#191815] px-3.5 py-2 text-xs font-medium text-[#B5B0A6] hover:text-[#F1EFEA] cursor-pointer"
              >
                Reset Defaults
              </button>
              <button
                type="submit"
                className="rounded-lg bg-[#E2C27E] px-4 py-2 text-xs font-semibold text-[#11100C] hover:bg-[#ECD195] cursor-pointer"
              >
                Save Preferences
              </button>
            </div>
          </div>
        </div>

        {/* FastAPI Contract Reference */}
        <aside className="surface-panel rounded-xl p-5 space-y-3 h-fit">
          <h3 className="text-sm font-semibold text-[#F1EFEA]">Expected FastAPI Routes</h3>
          <p className="text-xs text-[#847F75]">
            Typed service calls in <span className="font-mono text-[#D8D3C8]">src/lib/api/</span> map to these endpoints:
          </p>
          <ul className="space-y-2 border-t border-[#22211E] pt-3 font-mono text-[11px] text-[#B5B0A6]">
            <li>GET {FASTAPI_ENDPOINTS.health}</li>
            <li>GET /api/v1/overview?timeframe=30D</li>
            <li>GET {FASTAPI_ENDPOINTS.quotes}</li>
            <li>GET /api/v1/market/candles</li>
            <li>GET {FASTAPI_ENDPOINTS.strategies}</li>
            <li>GET /api/v1/orderflow</li>
            <li>GET {FASTAPI_ENDPOINTS.alerts}</li>
            <li>GET {FASTAPI_ENDPOINTS.riskProfile}</li>
            <li>GET {FASTAPI_ENDPOINTS.paperPositions}</li>
          </ul>
        </aside>
      </form>
    </div>
  );
}

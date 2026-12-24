import { useEffect, useState, type FormEvent } from 'react';
import { ENDPOINTS, normaliseDataMode } from '../lib/api/config';
import { SYMBOL_MAP } from '../lib/api/symbols';
import type { ChartTimeframe, IndexSymbol, TerminalSettings } from '../types/trading';
import { SectionHeader } from '../components/ui/Primitives';
import { getSessionApiKey, setSessionApiKey } from '../lib/api/client';
import { requestBrowserNotifications } from '../lib/api/notifications';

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
        meta="Workspace Configuration · Stored in this browser only"
        title="Settings"
        subtitle="Choose the data source, the FastAPI backend URL and your default chart preferences."
      />

      <SessionSecurityPanel />

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <div className="surface-panel rounded-xl p-5 space-y-5 xl:col-span-2">
          <div>
            <h2 className="text-sm font-semibold text-[#F1EFEA]">Backend API Adapter</h2>
            <p className="mt-0.5 text-xs text-[#847F75]">
              Live mode reads real data from the TradePilot FastAPI backend (MT5 quotes are read-only).
              Mock mode shows labelled simulated data only and makes no backend requests.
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
                    dataMode: normaliseDataMode(e.target.value),
                  }))
                }
                className="w-full rounded-lg border border-[#292723] bg-[#11110F] px-3 py-2 text-sm text-[#F1EFEA] focus:border-[#C9A65C] focus:outline-none"
              >
                <option value="live">Live: FastAPI backend (default)</option>
                <option value="mock">Mock: simulated prototype data</option>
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
                <option value="NAS100">NAS100 ({SYMBOL_MAP.NAS100.brokerSymbol})</option>
                <option value="US30">US30 ({SYMBOL_MAP.US30.brokerSymbol})</option>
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

        {/* Backend endpoint reference */}
        <aside className="surface-panel rounded-xl p-5 space-y-3 h-fit">
          <h3 className="text-sm font-semibold text-[#F1EFEA]">Backend Endpoints Used</h3>
          <p className="text-xs text-[#847F75]">
            Read-only calls made in live mode by <span className="font-mono text-[#D8D3C8]">src/lib/api/</span>:
          </p>
          <ul className="space-y-2 border-t border-[#22211E] pt-3 font-mono text-[11px] text-[#B5B0A6]">
            <li>GET {ENDPOINTS.health}</li>
            <li>GET {ENDPOINTS.mt5Status}</li>
            <li>GET /alerts</li>
            <li>GET {ENDPOINTS.strategyCatalog}</li>
            <li>GET /market-data/quote-bars/&#123;symbol&#125;</li>
            <li>GET /market-profile/tpo/&#123;symbol&#125;</li>
            <li>GET /order-flow/summary/&#123;symbol&#125;</li>
          </ul>
          <div className="border-t border-[#22211E] pt-3 space-y-1.5 text-[11px] text-[#847F75]">
            <p className="font-medium text-[#B5B0A6]">No backend support (shown as unavailable or simulated):</p>
            <p>Account performance &amp; equity, CFD order flow / CVD / footprint, strategy performance, paper-trading server, risk profile storage.</p>
          </div>
        </aside>
      </form>
    </div>
  );
}

function SessionSecurityPanel() {
  const [key, setKey] = useState('');
  const [hasKey, setHasKey] = useState(() => Boolean(getSessionApiKey()));
  const [permission, setPermission] = useState<string>(
    (globalThis as { Notification?: typeof Notification }).Notification?.permission ?? 'unsupported');

  return (
    <section className="surface-panel rounded-xl p-5 space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-[#F1EFEA]">Backend API key and browser alerts</h2>
        <p className="mt-0.5 text-xs text-[#847F75]">
          If the backend sets TRADEPILOT_API_KEY, enter it here to change the watchlist, strategy switches or kill switch.
          The key is kept in this browser tab's session only. It is never saved to disk or built into the app.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
               placeholder={hasKey ? 'Key set for this session' : 'API key (optional)'}
               className="min-w-[240px] rounded-md border border-[#272622] bg-[#11110F] px-3 py-1.5 text-xs text-[#F1EFEA] outline-none focus:border-[#544A32]" />
        <button type="button" onClick={() => { setSessionApiKey(key.trim() || null); setHasKey(Boolean(key.trim())); setKey(''); }}
                className="rounded-md border border-[#3A3630] px-3 py-1.5 text-xs text-[#D8D3C8] hover:border-[#544A32] cursor-pointer">Use key</button>
        {hasKey && (
          <button type="button" onClick={() => { setSessionApiKey(null); setHasKey(false); }}
                  className="rounded-md border border-[#3A3630] px-3 py-1.5 text-xs text-[#9A958B] cursor-pointer">Forget key</button>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3 text-xs text-[#B5B0A6]">
        <span>Browser notifications: <b>{permission}</b></span>
        {permission === 'default' && (
          <button type="button" onClick={async () => setPermission(await requestBrowserNotifications())}
                  className="rounded-md border border-[#3A3630] px-3 py-1.5 text-xs text-[#D8D3C8] cursor-pointer">Enable browser notifications</button>
        )}
      </div>
    </section>
  );
}

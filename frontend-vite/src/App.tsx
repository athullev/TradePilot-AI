/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { TerminalShell } from './components/layout/TerminalShell';
import { DEFAULT_API_CONFIG, normaliseDataMode, setRuntimeApiConfig } from './lib/api/config';
import { MOCK_ALERTS } from './lib/api/mockData';
import { summariseConnection } from './lib/api/mappers';
import { useHealth, useStrategyAlerts } from './lib/api/useBackendData';
import type {
  IndexSymbol,
  NavPageId,
  TerminalSettings,
  TradingAlert,
} from './types/trading';
import { OverviewPage } from './pages/OverviewPage';
import { MarketWatchPage } from './pages/MarketWatchPage';
import { ChartsPage } from './pages/ChartsPage';
import { StrategyCentrePage } from './pages/StrategyCentrePage';
import { OrderFlowPage } from './pages/OrderFlowPage';
import { AlertsPage } from './pages/AlertsPage';
import { RiskManagementPage } from './pages/RiskManagementPage';
import { PaperTradingPage } from './pages/PaperTradingPage';
import { SettingsPage } from './pages/SettingsPage';
import { TradeMonitorPage } from './pages/TradeMonitorPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
// Loaded on demand: keeps the Elliott Wave analysis UI out of the initial bundle.
const ElliottWavePage = lazy(() => import('./pages/ElliottWavePage').then((m) => ({ default: m.ElliottWavePage })));
const CryptoAnalysisPage = lazy(() => import('./pages/CryptoAnalysisPage').then((m) => ({ default: m.CryptoAnalysisPage })));

const SETTINGS_STORAGE_KEY = 'tradepilot_settings_v1';

const DEFAULT_SETTINGS: TerminalSettings = {
  apiBaseUrl: DEFAULT_API_CONFIG.baseUrl,
  dataMode: DEFAULT_API_CONFIG.dataMode,
  defaultSymbol: 'NAS100',
  defaultTimeframe: '5m',
  defaultRiskPct: 0.75,
  accountLabel: 'SIM-ALPHA',
  timezone: 'UTC',
  compactRows: false,
};

function loadInitialSettings(): TerminalSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const stored = { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
    // Legacy "fastapi" mode from earlier builds means live.
    return { ...stored, dataMode: normaliseDataMode(stored.dataMode) };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export default function App() {
  const [activePage, setActivePage] = useState<NavPageId>('overview');
  const [settings, setSettings] = useState<TerminalSettings>(loadInitialSettings);
  const [chartSymbol, setChartSymbol] = useState<IndexSymbol>(settings.defaultSymbol);
  // Apply settings before any child reads the API configuration.
  setRuntimeApiConfig({ baseUrl: settings.apiBaseUrl, dataMode: settings.dataMode });
  const mockMode = settings.dataMode === 'mock';

  // Local alert rules live only in this browser. Mock mode starts with the
  // simulated examples; live mode starts empty (nothing is invented).
  const [alerts, setAlerts] = useState<TradingAlert[]>(() => (mockMode ? MOCK_ALERTS : []));

  // Never carry simulated example rules into live mode (or vice versa).
  const previousMode = useRef(mockMode);
  useEffect(() => {
    if (previousMode.current !== mockMode) {
      previousMode.current = mockMode;
      setAlerts(mockMode ? MOCK_ALERTS : []);
    }
  }, [mockMode]);

  const health = useHealth();
  const strategyAlerts = useStrategyAlerts();
  const connection = summariseConnection(health.data, health.error, mockMode);

  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
    } catch {
      // Ignore storage quota errors in restricted sandboxes
    }
  }, [settings]);

  const activeAlertsCount = mockMode
    ? alerts.filter((a) => a.active).length
    : (strategyAlerts.data?.alerts ?? []).filter((a) => a.status === 'new').length;

  const handleAddAlert = (alert: TradingAlert) => {
    setAlerts((prev) => [alert, ...prev]);
  };

  const handleToggleAlert = (id: string) => {
    setAlerts((prev) =>
      prev.map((a) => (a.id === id ? { ...a, active: !a.active } : a)),
    );
  };

  const handleDeleteAlert = (id: string) => {
    setAlerts((prev) => prev.filter((a) => a.id !== id));
  };

  const renderPage = () => {
    switch (activePage) {
      case 'overview':
        return (
          <OverviewPage
            onNavigate={setActivePage}
            onSelectChartSymbol={setChartSymbol}
          />
        );
      case 'market-watch':
        return (
          <MarketWatchPage
            onSelectChartSymbol={setChartSymbol}
            onNavigate={setActivePage}
          />
        );
      case 'charts':
        return (
          <ChartsPage
            symbol={chartSymbol}
            onSymbolChange={setChartSymbol}
          />
        );
      case 'strategies':
        return <StrategyCentrePage onNavigate={setActivePage} />;
      case 'order-flow':
        return <OrderFlowPage />;
      case 'elliott-wave':
        return (
          <Suspense fallback={<p className="p-4 text-xs text-[#9A958B]">Loading Elliott Wave analysis…</p>}>
            <ElliottWavePage />
          </Suspense>
        );
      case 'crypto-analysis':
        return (
          <Suspense fallback={<p className="p-4 text-xs text-[#9A958B]">Loading crypto analysis…</p>}>
            <CryptoAnalysisPage />
          </Suspense>
        );
      case 'alerts':
        return (
          <AlertsPage
            alerts={alerts}
            onAddAlert={handleAddAlert}
            onToggleAlert={handleToggleAlert}
            onDeleteAlert={handleDeleteAlert}
          />
        );
      case 'trade-monitor':
        return <TradeMonitorPage />;
      case 'analytics':
        return <AnalyticsPage />;
      case 'risk':
        return <RiskManagementPage />;
      case 'paper-trading':
        return <PaperTradingPage />;
      case 'settings':
        return (
          <SettingsPage
            settings={settings}
            onSave={setSettings}
            onResetDefaults={() => setSettings(DEFAULT_SETTINGS)}
          />
        );
    }
  };

  return (
    <TerminalShell
      activePage={activePage}
      onNavigate={setActivePage}
      accountLabel={settings.accountLabel}
      activeAlertsCount={activeAlertsCount}
      dataMode={settings.dataMode}
      connection={connection}
    >
      {renderPage()}
    </TerminalShell>
  );
}

/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useEffect, useState } from 'react';
import { TerminalShell } from './components/layout/TerminalShell';
import { DEFAULT_API_CONFIG } from './lib/api/config';
import { MOCK_ALERTS } from './lib/api/mockData';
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
    return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export default function App() {
  const [activePage, setActivePage] = useState<NavPageId>('overview');
  const [settings, setSettings] = useState<TerminalSettings>(loadInitialSettings);
  const [chartSymbol, setChartSymbol] = useState<IndexSymbol>(settings.defaultSymbol);
  const [alerts, setAlerts] = useState<TradingAlert[]>(MOCK_ALERTS);

  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
    } catch {
      // Ignore storage quota errors in restricted sandboxes
    }
  }, [settings]);

  const activeAlertsCount = alerts.filter((a) => a.active).length;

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
        return <StrategyCentrePage />;
      case 'order-flow':
        return <OrderFlowPage />;
      case 'alerts':
        return (
          <AlertsPage
            alerts={alerts}
            onAddAlert={handleAddAlert}
            onToggleAlert={handleToggleAlert}
            onDeleteAlert={handleDeleteAlert}
          />
        );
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
    >
      {renderPage()}
    </TerminalShell>
  );
}

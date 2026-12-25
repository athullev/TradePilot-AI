import { useState, type ReactNode } from 'react';
import {
  Activity,
  BarChart3,
  Bitcoin,
  Briefcase,
  Bell,
  CandlestickChart,
  Layers,
  LayoutDashboard,
  Menu,
  PieChart,
  Settings,
  ShieldAlert,
  TrendingUp,
  Waves,
  X,
} from 'lucide-react';
import type { NavPageId } from '../../types/trading';
import type { DataMode } from '../../lib/api/config';
import type { ConnectionSummary } from '../../lib/api/mappers';
import { MockDataBanner } from '../ui/Primitives';
import { NotificationBell } from '../platform/PlatformPanels';

interface NavItem {
  id: NavPageId;
  label: string;
  section: 'Workspace' | 'Intelligence' | 'Execution';
  icon: typeof LayoutDashboard;
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Overview', section: 'Workspace', icon: LayoutDashboard },
  { id: 'market-watch', label: 'Market Watch', section: 'Workspace', icon: TrendingUp },
  { id: 'charts', label: 'Charts', section: 'Workspace', icon: CandlestickChart },
  { id: 'strategies', label: 'Strategy Centre', section: 'Intelligence', icon: Layers },
  { id: 'order-flow', label: 'Order Flow', section: 'Intelligence', icon: Activity },
  { id: 'elliott-wave', label: 'Elliott Wave', section: 'Intelligence', icon: Waves },
  { id: 'crypto-analysis', label: 'Crypto Elliott', section: 'Intelligence', icon: Bitcoin },
  { id: 'alerts', label: 'Alerts', section: 'Intelligence', icon: Bell },
  { id: 'trade-monitor', label: 'Trade Monitor', section: 'Execution', icon: Briefcase },
  { id: 'analytics', label: 'Analytics', section: 'Execution', icon: PieChart },
  { id: 'risk', label: 'Risk Management', section: 'Execution', icon: ShieldAlert },
  { id: 'paper-trading', label: 'Paper Trading', section: 'Execution', icon: BarChart3 },
  { id: 'settings', label: 'Settings', section: 'Execution', icon: Settings },
];

const CONNECTION_DOT: Record<ConnectionSummary['state'], string> = {
  mock: 'bg-[#8F8A80]',
  loading: 'bg-[#8F8A80]',
  backend_unreachable: 'bg-[#F27979]',
  mt5_disconnected: 'bg-[#F27979]',
  stale: 'bg-[#F0B35A]',
  live: 'bg-[#4ADEA8]',
};

const SECTIONS: NavItem['section'][] = ['Workspace', 'Intelligence', 'Execution'];

interface TerminalShellProps {
  activePage: NavPageId;
  onNavigate: (page: NavPageId) => void;
  accountLabel: string;
  activeAlertsCount: number;
  dataMode: DataMode;
  connection: ConnectionSummary;
  children: ReactNode;
}

function BrandMark() {
  return (
    <div className="flex items-center gap-2.5 whitespace-nowrap shrink-0">
      <svg
        width="26"
        height="26"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect x="1" y="1" width="26" height="26" rx="6" fill="#1B1A16" stroke="#363228" />
        <path d="M7.5 19.5V11.5L13 15.5L20.5 8.5" stroke="#E2C27E" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
        <path d="M16.5 8.5H20.5V12.5" stroke="#E2C27E" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight text-[#F1EFEA]">
        TradePilot AI
      </span>
    </div>
  );
}

export function TerminalShell({
  activePage,
  onNavigate,
  accountLabel,
  activeAlertsCount,
  dataMode,
  connection,
  children,
}: TerminalShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const currentItem = NAV_ITEMS.find((n) => n.id === activePage) ?? NAV_ITEMS[0];

  const handleSelect = (page: NavPageId) => {
    onNavigate(page);
    setMobileOpen(false);
  };

  const renderNavLinks = () => (
    <div className="flex-1 overflow-y-auto px-3 py-4 space-y-6">
      {SECTIONS.map((section) => (
        <div key={section}>
          <p className="mb-2 px-2.5 text-[11px] font-medium text-[#706B62]">
            {section}
          </p>
          <ul className="space-y-0.5">
            {NAV_ITEMS.filter((item) => item.section === section).map((item) => {
              const Icon = item.icon;
              const isActive = activePage === item.id;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => handleSelect(item.id)}
                    aria-current={isActive ? 'page' : undefined}
                    className={`flex w-full items-center justify-between gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors duration-150 cursor-pointer whitespace-nowrap ${
                      isActive
                        ? 'bg-[#1F1D18] text-[#E2C27E]'
                        : 'text-[#A29D93] hover:bg-[#191815] hover:text-[#ECE8DF]'
                    }`}
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          isActive ? 'text-[#E2C27E]' : 'text-[#767168]'
                        }`}
                        strokeWidth={1.75}
                      />
                      <span className="truncate">{item.label}</span>
                    </span>
                    {item.id === 'alerts' && activeAlertsCount > 0 && (
                      <span className="font-mono text-[11px] tabular-nums text-[#C9A65C]">
                        {activeAlertsCount}
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );

  return (
    <div className="min-h-screen bg-[#0C0C0B] text-[#F1EFEA] flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:w-[236px] lg:shrink-0 lg:flex-col border-r border-[#22211E] bg-[#10100E] sticky top-0 h-screen">
        <div className="flex h-14 items-center px-4 border-b border-[#22211E]">
          <button
            type="button"
            onClick={() => handleSelect('overview')}
            className="cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-[#E2C27E] rounded-md"
          >
            <BrandMark />
          </button>
        </div>

        {renderNavLinks()}

        <div className="border-t border-[#22211E] p-3.5 space-y-2">
          <div className="rounded-lg border border-[#252420] bg-[#151512] px-3 py-2.5">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-[#C9A65C]">
              <span className={`h-1.5 w-1.5 rounded-full ${CONNECTION_DOT[connection.state]}`} aria-hidden="true" />
              {dataMode === 'mock' ? 'Mock mode · simulated data' : connection.label}
            </p>
            <p className="mt-0.5 truncate font-mono text-xs text-[#D8D3C8]">
              {accountLabel}
            </p>
            <p className="mt-1 text-[11px] text-[#7A756B]">
              No real-money execution · Demo orders only in DEMO_AUTO
            </p>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <button
            type="button"
            aria-label="Close navigation menu"
            onClick={() => setMobileOpen(false)}
            className="fixed inset-0 bg-black/70 cursor-pointer"
          />
          <aside className="relative z-10 flex w-[264px] max-w-[82vw] flex-col border-r border-[#262522] bg-[#10100E] h-full">
            <div className="flex h-14 items-center justify-between px-4 border-b border-[#22211E]">
              <BrandMark />
              <button
                type="button"
                aria-label="Close sidebar"
                onClick={() => setMobileOpen(false)}
                className="flex h-9 w-9 items-center justify-center rounded-md text-[#9A958B] hover:bg-[#1C1B18] hover:text-[#F1EFEA] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavLinks()}
            <div className="border-t border-[#22211E] p-3.5 text-xs text-[#847F75]">
              {dataMode === 'mock' ? 'Mock mode · simulated data' : connection.label} · Paper orders are virtual only
            </div>
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar — 3 clean zones */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b border-[#22211E] bg-[#0F0F0D]/95 px-4 backdrop-blur-sm sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileOpen(true)}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-[#262522] bg-[#161614] text-[#C5C0B6] hover:text-[#F1EFEA] lg:hidden cursor-pointer"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-xs text-[#847F75] min-w-0">
              <span className="hidden sm:inline whitespace-nowrap shrink-0">TradePilot AI</span>
              <span className="hidden sm:inline text-[#4D4A43]" aria-hidden="true">/</span>
              <span className="truncate font-medium text-[#ECE8DF] text-sm">
                {currentItem.label}
              </span>
            </div>
          </div>

          <div className="hidden md:flex items-center gap-3 text-xs text-[#8F8A80] whitespace-nowrap shrink-0">
            <span className="flex items-center gap-1.5" title={connection.detail}>
              <span className={`h-1.5 w-1.5 rounded-full ${CONNECTION_DOT[connection.state]}`} aria-hidden="true" />
              {connection.label}
            </span>
            <span aria-hidden="true" className="text-[#45423C]">·</span>
            <span>MT5 demo · watchlist instruments</span>
            <span aria-hidden="true" className="text-[#45423C]">·</span>
            <span className="font-mono tabular-nums text-[#C9A65C]">{accountLabel}</span>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <NotificationBell />
            <button
              type="button"
              onClick={() => onNavigate('paper-trading')}
              className="whitespace-nowrap shrink-0 rounded-lg bg-[#E2C27E] px-3.5 py-1.5 text-xs font-semibold text-[#11100C] transition-colors duration-150 hover:bg-[#ECD195] cursor-pointer"
            >
              Paper Order
            </button>
          </div>
        </header>

        {dataMode === 'mock' && (
          <MockDataBanner text="Mock mode · Simulated prototype data · Not live market prices · Switch to Live in Settings" />
        )}

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 pb-20 lg:pb-10">
          <div className="mx-auto w-full max-w-[1360px]">{children}</div>
        </main>

        {/* Mobile Bottom Quick Nav */}
        <nav
          aria-label="Mobile quick navigation"
          className="fixed bottom-0 inset-x-0 z-30 flex items-center justify-around border-t border-[#22211E] bg-[#10100E]/95 py-2 backdrop-blur-sm lg:hidden"
        >
          {(
            [
              { id: 'overview', label: 'Overview', icon: LayoutDashboard },
              { id: 'market-watch', label: 'Markets', icon: TrendingUp },
              { id: 'charts', label: 'Charts', icon: CandlestickChart },
              { id: 'order-flow', label: 'Flow', icon: Activity },
              { id: 'paper-trading', label: 'Paper', icon: BarChart3 },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            const active = activePage === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                className={`flex flex-col items-center gap-1 px-2 py-1 text-[11px] font-medium cursor-pointer whitespace-nowrap ${
                  active ? 'text-[#E2C27E]' : 'text-[#888379]'
                }`}
              >
                <Icon className="h-4 w-4" strokeWidth={1.75} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}

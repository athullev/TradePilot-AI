
"use client";

import { useEffect, useState } from "react";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";

const marketData = [
  { symbol: "NAS100", name: "NASDAQ 100", price: "21,845.60", change: "+1.24%", positive: true, status: "SIMULATED" },
  { symbol: "US30", name: "Dow Jones 30", price: "43,285.20", change: "+0.68%", positive: true, status: "SIMULATED" },
];

const strategies = [
  { name: "Mean Reversion", detail: "Value area reversal model", status: "MONITORING", color: "blue", score: "78", direction: "BULLISH" },
  { name: "Trend Following", detail: "Breakout acceptance model", status: "WAITING", color: "gray", score: "42", direction: "NEUTRAL" },
  { name: "Momentum Squeeze", detail: "Tape speed and large prints", status: "MONITORING", color: "purple", score: "71", direction: "BULLISH" },
];

const alerts = [
  { time: "10:42:18", title: "Mean Reversion", detail: "Bullish setup detected · NASDAQ", type: "SIGNAL", color: "blue" },
  { time: "10:38:06", title: "Momentum Squeeze", detail: "Momentum confirmation · NASDAQ", type: "SIGNAL", color: "purple" },
  { time: "10:31:52", title: "Risk validation", detail: "Position sizing approved · US30", type: "RISK", color: "green" },
];

type BackendStatus = "checking" | "online" | "offline";

function SidebarIcon({ children }: { children: string }) {
  return <span className="sidebar-icon">{children}</span>;
}

export default function Home() {
  const [backendStatus, setBackendStatus] =
    useState<BackendStatus>("checking");

  useEffect(() => {
    let active = true;

    const checkBackend = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/health`, {
          method: "GET",
          cache: "no-store",
        });

        if (active) {
          setBackendStatus(response.ok ? "online" : "offline");
        }
      } catch {
        if (active) {
          setBackendStatus("offline");
        }
      }
    };

    checkBackend();

    const intervalId = window.setInterval(checkBackend, 10000);

    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const backendOnline = backendStatus === "online";

  return (
    <main className="dashboard-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">T<span>P</span></div>
          <div>
            <div className="brand-name">TRADEPILOT</div>
            <div className="brand-subtitle">INTELLIGENCE PLATFORM</div>
          </div>
        </div>

        <div className="workspace-label">WORKSPACE</div>
        <nav className="navigation">
          <a className="nav-item active" href="#overview"><SidebarIcon>◫</SidebarIcon>Overview</a>
          <a className="nav-item" href="#markets"><SidebarIcon>◈</SidebarIcon>Market Watch</a>
          <a className="nav-item" href="#orderflow"><SidebarIcon>⌁</SidebarIcon>Order Flow</a>
          <a className="nav-item" href="#strategies"><SidebarIcon>⌘</SidebarIcon>Strategy Centre</a>
          <a className="nav-item" href="#alerts"><SidebarIcon>♧</SidebarIcon>Alert Centre <span className="nav-count">3</span></a>
        </nav>

        <div className="workspace-label secondary-label">MANAGEMENT</div>
        <nav className="navigation">
          <a className="nav-item" href="#risk"><SidebarIcon>◉</SidebarIcon>Risk Management</a>
          <a className="nav-item" href="#paper"><SidebarIcon>▤</SidebarIcon>Paper Trading</a>
          <a className="nav-item" href="#analytics"><SidebarIcon>▥</SidebarIcon>Analytics</a>
        </nav>

        <div className="sidebar-bottom">
          <div className="connection-card">
            <div className="connection-heading">
              <span className={`status-dot ${backendOnline ? "green-dot" : "amber-dot"}`} />
              SYSTEM STATUS
            </div>
            <div className="connection-main">
              {backendStatus === "checking"
                ? "Connecting..."
                : backendOnline
                  ? "Backend online"
                  : "Backend offline"}
            </div>
            <div className="connection-sub">
              {backendOnline
                ? "FastAPI health check successful"
                : backendStatus === "checking"
                  ? "Checking FastAPI connection"
                  : "Cannot reach FastAPI server"}
            </div>
          </div>
          <div className="profile">
            <div className="avatar">TP</div>
            <div className="profile-info">
              <strong>Trader Workspace</strong>
              <span>Demo environment</span>
            </div>
            <span className="profile-menu">···</span>
          </div>
        </div>
      </aside>

      <section className="main-area" id="overview">
        <header className="topbar">
          <div>
            <div className="breadcrumb">Workspace <span>/</span> Overview</div>
            <h1>Market Overview</h1>
          </div>
          <div className="topbar-right">
            <div className="environment-pill"><span className="status-dot blue-dot" /> SIMULATION MODE</div>
            <div className="topbar-date">DEC 20, 2026</div>
            <button className="settings-button" aria-label="Settings">⚙</button>
          </div>
        </header>

        <div className="content">
          <div className="welcome-row">
            <div>
              <h2>Trading intelligence, <span>in one place.</span></h2>
              <p>Monitor markets, evaluate order flow and track your strategy signals.</p>
            </div>
            <div className="market-session"><span className="status-dot amber-dot" /> Markets closed</div>
          </div>

          <div className="notice-bar">
            <span className="notice-icon">ⓘ</span>
            <span><strong>Simulation environment.</strong> All displayed prices, account metrics and chart values are illustrative. No live market feed is currently connected.</span>
          </div>

          <section className="metrics-grid">
            <div className="metric-card">
              <div className="metric-label">ACCOUNT BALANCE <span>↗</span></div>
              <div className="metric-value">$100,000.00</div>
              <div className="metric-foot"><span className="metric-neutral">DEMO ACCOUNT</span> <span>Simulated capital</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label">DAILY P&L <span>◷</span></div>
              <div className="metric-value positive-text">+$425.80</div>
              <div className="metric-foot"><span className="positive-text">+0.43%</span><span>Illustrative result</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label">ACTIVE STRATEGIES <span>⌘</span></div>
              <div className="metric-value">02 <small>/ 03</small></div>
              <div className="metric-foot"><span className="metric-neutral">2 MONITORING</span><span>1 waiting</span></div>
            </div>
            <div className="metric-card">
              <div className="metric-label">OPEN ALERTS <span>♧</span></div>
              <div className="metric-value">03</div>
              <div className="metric-foot"><span className="metric-neutral">2 SIGNALS</span><span>1 risk event</span></div>
            </div>
          </section>

          <div className="dashboard-grid">
            <section className="panel chart-panel" id="markets">
              <div className="panel-header">
                <div>
                  <div className="section-eyebrow">MARKET PERFORMANCE</div>
                  <h3>NASDAQ 100 <span className="symbol-tag">NAS100</span></h3>
                </div>
                <div className="chart-price">
                  <strong>21,845.60</strong>
                  <span className="positive-text">+1.24% today</span>
                </div>
              </div>
              <div className="chart-controls">
                <div className="chart-tabs"><span className="selected">1H</span><span>4H</span><span>1D</span><span>1W</span></div>
                <span className="chart-sim-label">ILLUSTRATIVE CHART</span>
              </div>
              <div className="chart-wrap">
                <svg viewBox="0 0 760 245" role="img" aria-label="Illustrative NASDAQ price chart" preserveAspectRatio="none">
                  <defs>
                    <linearGradient id="chartFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#3b82f6" stopOpacity=".25" />
                      <stop offset="100%" stopColor="#3b82f6" stopOpacity="0" />
                    </linearGradient>
                  </defs>
                  {[35, 85, 135, 185, 235].map((y) => <line key={y} x1="0" y1={y} x2="760" y2={y} stroke="#202a38" strokeDasharray="4 5" />)}
                  <path d="M0 190 L35 175 L65 185 L100 148 L135 160 L170 120 L205 140 L240 110 L275 125 L310 95 L345 110 L380 80 L415 100 L450 68 L485 86 L520 58 L555 80 L590 48 L625 63 L660 35 L695 51 L730 28 L760 35 L760 245 L0 245 Z" fill="url(#chartFill)" />
                  <path d="M0 190 L35 175 L65 185 L100 148 L135 160 L170 120 L205 140 L240 110 L275 125 L310 95 L345 110 L380 80 L415 100 L450 68 L485 86 L520 58 L555 80 L590 48 L625 63 L660 35 L695 51 L730 28 L760 35" fill="none" stroke="#4c9aff" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
                  <line x1="0" y1="120" x2="760" y2="120" stroke="#3b82f6" strokeDasharray="5 5" opacity=".45" />
                  <circle cx="760" cy="35" r="4" fill="#4c9aff" />
                </svg>
                <div className="chart-y-labels"><span>21,900</span><span>21,850</span><span>21,800</span><span>21,750</span><span>21,700</span></div>
              </div>
              <div className="chart-x-labels"><span>09:00</span><span>10:00</span><span>11:00</span><span>12:00</span><span>13:00</span><span>14:00</span><span>15:00</span></div>
              <div className="chart-footer"><span><i className="legend-line" /> Price movement</span><span>Sample data · Not a live feed</span></div>
            </section>

            <section className="panel watchlist-panel">
              <div className="panel-header">
                <div><div className="section-eyebrow">INSTRUMENTS</div><h3>Market Watch</h3></div>
                <span className="live-label"><span className="status-dot amber-dot" /> DEMO</span>
              </div>
              <div className="watchlist-head"><span>INSTRUMENT</span><span>LAST PRICE</span><span>CHANGE</span></div>
              {marketData.map((market) => (
                <div className="watch-row" key={market.symbol}>
                  <div className="instrument"><div className="instrument-icon">{market.symbol === "US30" ? "D" : "N"}</div><div><strong>{market.symbol}</strong><span>{market.name}</span></div></div>
                  <strong className="watch-price">{market.price}</strong>
                  <span className="watch-change positive-text">{market.change}</span>
                </div>
              ))}
              <div className="watchlist-footer"><span className="status-dot amber-dot" /> Waiting for live broker quotes</div>
            </section>
          </div>

          <div className="lower-grid">
            <section className="panel strategies-panel" id="strategies">
              <div className="panel-header">
                <div><div className="section-eyebrow">AUTOMATED ANALYSIS</div><h3>Strategy Centre</h3></div>
                <span className="panel-link">3 MODELS</span>
              </div>
              <div className="strategy-list">
                {strategies.map((strategy) => (
                  <div className="strategy-row" key={strategy.name}>
                    <div className={`strategy-indicator ${strategy.color}`} />
                    <div className="strategy-info"><strong>{strategy.name}</strong><span>{strategy.detail}</span></div>
                    <div className="strategy-score"><strong>{strategy.score}</strong><span>SCORE</span></div>
                    <div className="strategy-state"><span className={`state-pill ${strategy.color}`}>{strategy.status}</span><span>{strategy.direction}</span></div>
                  </div>
                ))}
              </div>
              <div className="strategy-note">Signal scores represent confirmation strength, not probability of profit.</div>
            </section>

            <section className="panel orderflow-panel" id="orderflow">
              <div className="panel-header">
                <div><div className="section-eyebrow">MARKET MICROSTRUCTURE</div><h3>Order Flow Snapshot</h3></div>
                <span className="panel-link">SIMULATED</span>
              </div>
              <div className="flow-metrics">
                <div><span>CVD</span><strong className="positive-text">+1,284</strong><small>Positive delta</small></div>
                <div><span>FOOTPRINT</span><strong>+326</strong><small>Net delta</small></div>
                <div><span>TAPE SPEED</span><strong>5.2 <small>t/s</small></strong><small>Trade activity</small></div>
                <div><span>ABSORPTION</span><strong className="positive-text">BUY</strong><small>Illustrative signal</small></div>
              </div>
              <div className="flow-disclaimer">Illustrative values only. Actual order-flow metrics require incoming market data.</div>
            </section>
          </div>

          <section className="panel alerts-panel" id="alerts">
            <div className="panel-header">
              <div><div className="section-eyebrow">ACTIVITY FEED</div><h3>Recent Alerts</h3></div>
              <span className="alert-count">03 EVENTS</span>
            </div>
            <div className="alerts-list">
              {alerts.map((alert) => (
                <div className="alert-row" key={alert.time}>
                  <span className="alert-time">{alert.time}</span>
                  <span className={`alert-indicator ${alert.color}`} />
                  <div className="alert-description"><strong>{alert.title}</strong><span>{alert.detail}</span></div>
                  <span className={`alert-type ${alert.color}`}>{alert.type}</span>
                </div>
              ))}
            </div>
          </section>

          <footer className="dashboard-footer">
            <span>TRADEPILOT AI <span className="footer-muted">· MVP DEVELOPMENT BUILD</span></span>
            <span>DATA MODE: SIMULATED <span className="footer-separator">|</span> BROKER: NOT CONNECTED</span>
          </footer>
        </div>
      </section>
    </main>
  );
}

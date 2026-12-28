import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CandlestickChart,
  CheckCircle2,
  Cpu,
  Globe,
  Layers,
  Lock,
  MessageCircle,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import BrokerSafetyPanel from './components/BrokerSafetyPanel';
import ChartsAndIndicators from './components/ChartsAndIndicators';
import DhanIntegrationPanel from './components/DhanIntegrationPanel';
import PinLockScreen from './components/PinLockScreen';
import SevenGateBacktestPanel from './components/SevenGateBacktestPanel';
import Stock360Modal from './components/Stock360Modal';
import TradeJournalPanel from './components/TradeJournalPanel';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  BacktestResponse,
  DashboardPayload,
  IntradayScannerRow,
  OptionChainResponse,
  OptimizerResponse,
  PayoffResponse,
  RiskConfig,
  Signal,
} from './types';

type TabKey = 'overview' | 'charts' | 'risk' | 'signals' | 'options' | 'optimizer' | 'execution';

const fmtINR = (v: number, compact = false): string => {
  if (!Number.isFinite(v)) return '₹0';
  if (compact) {
    const abs = Math.abs(v);
    const sign = v < 0 ? '-' : '';
    if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toFixed(2)}Cr`;
    if (abs >= 1e5) return `${sign}₹${(abs / 1e5).toFixed(2)}L`;
    return `${sign}₹${abs.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
  }
  return `₹${v.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
};

const fmtSignedINR = (v: number): string => `${v >= 0 ? '+' : '-'}${fmtINR(Math.abs(v))}`;
const fmtPct = (v: number, digits = 2): string => `${v >= 0 ? '+' : ''}${v.toFixed(digits)}%`;

const corrColor = (val: number): string => {
  if (val >= 0.75) return 'rgba(16, 185, 129, 0.55)';
  if (val >= 0.4) return 'rgba(16, 185, 129, 0.28)';
  if (val >= 0.15) return 'rgba(56, 189, 248, 0.18)';
  if (val <= -0.15) return 'rgba(244, 63, 94, 0.35)';
  return 'rgba(100, 116, 139, 0.16)';
};

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [data, setData] = useState<DashboardPayload | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [pinLocked, setPinLocked] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  // Options state
  const [optSymbol, setOptSymbol] = useState<string>('NIFTY50');
  const [optSearch, setOptSearch] = useState<string>('');
  const [optDte, setOptDte] = useState(7);
  const [optStrategy, setOptStrategy] = useState<'short_strangle' | 'iron_condor' | 'bull_call_spread'>('short_strangle');
  const [chain, setChain] = useState<OptionChainResponse | null>(null);
  const [payoff, setPayoff] = useState<PayoffResponse | null>(null);

  // Optimizer & Backtest state
  const [optMethod, setOptMethod] = useState('max_sharpe');
  const [optMaxWt, setOptMaxWt] = useState(0.25);
  const [optResult, setOptResult] = useState<OptimizerResponse | null>(null);
  const [btStrategy, setBtStrategy] = useState('momentum_rotation');
  const [btLookback, setBtLookback] = useState(20);
  const [btTopN, setBtTopN] = useState(4);
  const [btResult, setBtResult] = useState<BacktestResponse | null>(null);

  // Settings, Chart, Stress & Scanner state
  const [cfgDraft, setCfgDraft] = useState<RiskConfig | null>(null);
  const [showQuickEdit, setShowQuickEdit] = useState(false);
  const [globalSearch, setGlobalSearch] = useState('');
  const [stock360Symbol, setStock360Symbol] = useState<string | null>(null);
  const [stressCategory, setStressCategory] = useState<string>('All');
  const [expandedStressId, setExpandedStressId] = useState<string | null>('tariff_war');
  const [syncing, setSyncing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const inFlightRef = useRef(false);
  const [scannerRows, setScannerRows] = useState<IntradayScannerRow[]>([]);
  const [onlyAPlus, setOnlyAPlus] = useState(true);
  const [only10kSignals, setOnly10kSignals] = useState(false);
  const [chartSymbol, setChartSymbol] = useState('RELIANCE');

  const loadScanner = useCallback(async () => {
    const res = await fetch('/api/scanner/intraday');
    if (res.ok) {
      const json = await res.json();
      setScannerRows(json.rows || []);
    }
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 3600);
  }, []);

  const fetchDashboard = useCallback(
    async (manual = false) => {
      if (!manual && inFlightRef.current) return;
      inFlightRef.current = true;
      if (manual) setRefreshing(true);
      try {
        const res = await fetch('/api/dashboard');
        if (res.status === 401) {
          setPinLocked(true);
          setLoading(false);
          return;
        }
        if (!res.ok) {
          if (manual) showToast(`Refresh failed (HTTP ${res.status})`);
          return;
        }
        const json: DashboardPayload = await res.json();
        setPinLocked(false);
        setData(json);
        setCfgDraft((prev) => prev ?? json.config);
        setLoading(false);
        if (manual) showToast(`Snapshot refreshed (${json.timestamp_ist})`);
      } catch {
        if (manual) showToast('Refresh failed — backend unreachable');
      } finally {
        inFlightRef.current = false;
        if (manual) setRefreshing(false);
      }
    },
    [showToast]
  );

  const handleSyncLiveNSE = useCallback(async () => {
    setSyncing(true);
    try {
      const res = await fetch('/api/data/refresh?period=1y', { method: 'POST' });
      if (res.ok) {
        const json = await res.json();
        setData(json.dashboard);
        const st = json.status;
        showToast(
          `Synced ${st.live_count}/${st.total_symbols} live NSE symbols (${st.source_label}, VIX ${st.india_vix})`
        );
      } else {
        showToast('Live NSE sync failed — keeping cached data');
      }
    } catch {
      showToast('Live NSE sync failed — check backend connectivity');
    } finally {
      setSyncing(false);
    }
  }, [showToast]);

  useEffect(() => {
    fetchDashboard().catch(() => setLoading(false));

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const tok = sessionStorage.getItem('quant_token') || '';
    const wsUrl = `${proto}//${window.location.host}/ws/stream${tok ? `?token=${encodeURIComponent(tok)}` : ''}`;
    let socket: WebSocket | null = null;
    try {
      socket = new WebSocket(wsUrl);
      socket.onopen = () => setWsConnected(true);
      socket.onmessage = (evt) => {
        try {
          const payload: DashboardPayload = JSON.parse(evt.data);
          setData(payload);
          setLoading(false);
        } catch {
          // ignore malformed tick
        }
      };
      socket.onclose = () => setWsConnected(false);
      socket.onerror = () => setWsConnected(false);
    } catch {
      setWsConnected(false);
    }

    const fallbackTimer = window.setInterval(() => {
      if ((!socket || socket.readyState !== WebSocket.OPEN) && !inFlightRef.current) {
        fetchDashboard().catch(() => undefined);
      }
    }, 5000);

    return () => {
      window.clearInterval(fallbackTimer);
      socket?.close();
    };
  }, [fetchDashboard]);

  const loadOptionChainAndPayoff = useCallback(async () => {
    const r = await fetch(`/api/options/chain?symbol=${encodeURIComponent(optSymbol)}&dte=${optDte}`);
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      showToast(err.detail || `No option chain found for ${optSymbol}`);
      return;
    }
    const c: OptionChainResponse = await r.json();
    setChain(c);
    const atmIdx = c.chain.findIndex((row) => row.is_atm);
    if (atmIdx < 2 || atmIdx >= c.chain.length - 2) return;

    let legs: Record<string, unknown>[] = [];
    if (optStrategy === 'short_strangle') {
      const ceRow = c.chain[atmIdx + 2];
      const peRow = c.chain[atmIdx - 2];
      legs = [
        { option_type: 'CE', side: 'SELL', strike: ceRow.strike, premium: ceRow.ce_price, lots: 1, days_to_expiry: optDte, iv_pct: ceRow.ce_iv_pct },
        { option_type: 'PE', side: 'SELL', strike: peRow.strike, premium: peRow.pe_price, lots: 1, days_to_expiry: optDte, iv_pct: peRow.pe_iv_pct },
      ];
    } else if (optStrategy === 'iron_condor') {
      const sCe = c.chain[atmIdx + 2];
      const bCe = c.chain[atmIdx + 4];
      const sPe = c.chain[atmIdx - 2];
      const bPe = c.chain[atmIdx - 4];
      legs = [
        { option_type: 'CE', side: 'SELL', strike: sCe.strike, premium: sCe.ce_price, lots: 1, days_to_expiry: optDte, iv_pct: sCe.ce_iv_pct },
        { option_type: 'CE', side: 'BUY', strike: bCe.strike, premium: bCe.ce_price, lots: 1, days_to_expiry: optDte, iv_pct: bCe.ce_iv_pct },
        { option_type: 'PE', side: 'SELL', strike: sPe.strike, premium: sPe.pe_price, lots: 1, days_to_expiry: optDte, iv_pct: sPe.pe_iv_pct },
        { option_type: 'PE', side: 'BUY', strike: bPe.strike, premium: bPe.pe_price, lots: 1, days_to_expiry: optDte, iv_pct: bPe.pe_iv_pct },
      ];
    } else {
      const bCe = c.chain[atmIdx];
      const sCe = c.chain[atmIdx + 3];
      legs = [
        { option_type: 'CE', side: 'BUY', strike: bCe.strike, premium: bCe.ce_price, lots: 1, days_to_expiry: optDte, iv_pct: bCe.ce_iv_pct },
        { option_type: 'CE', side: 'SELL', strike: sCe.strike, premium: sCe.ce_price, lots: 1, days_to_expiry: optDte, iv_pct: sCe.ce_iv_pct },
      ];
    }
    const pr = await fetch('/api/options/payoff', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol: optSymbol, legs }),
    });
    if (pr.ok) {
      setPayoff(await pr.json());
    }
  }, [optSymbol, optDte, optStrategy, showToast]);

  useEffect(() => {
    if (activeTab === 'options') {
      loadOptionChainAndPayoff().catch(() => undefined);
    } else if (activeTab === 'signals') {
      loadScanner().catch(() => undefined);
    }
  }, [activeTab, loadOptionChainAndPayoff, loadScanner]);

  const runOptimizerAction = useCallback(async () => {
    const r = await fetch('/api/optimizer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method: optMethod, max_weight: optMaxWt }),
    });
    if (r.ok) {
      setOptResult(await r.json());
      showToast(`Portfolio optimized via ${optMethod.replace('_', ' ')}`);
    }
  }, [optMethod, optMaxWt, showToast]);

  const runBacktestAction = useCallback(async () => {
    const r = await fetch('/api/backtest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ strategy: btStrategy, lookback: btLookback, top_n: btTopN }),
    });
    if (r.ok) {
      setBtResult(await r.json());
      showToast(`Backtest completed (${btStrategy})`);
    }
  }, [btStrategy, btLookback, btTopN, showToast]);

  useEffect(() => {
    if (activeTab === 'optimizer') {
      if (!optResult) runOptimizerAction().catch(() => undefined);
      if (!btResult) runBacktestAction().catch(() => undefined);
    }
  }, [activeTab, optResult, btResult, runOptimizerAction, runBacktestAction]);

  const handleStageSignal = async (sig: Signal) => {
    const qty = sig.suggested_qty > 0 ? sig.suggested_qty : 1;
    try {
      const r = await fetch('/api/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol: sig.symbol,
          side: 'BUY',
          quantity: qty,
          segment: sig.segment,
          rationale: sig.rationale,
          source_signal_id: sig.signal_id,
          stop_loss: sig.stop_loss,
          target: sig.target,
          execute_immediately: false,
        }),
      });
      if (r.ok) {
        const json = await r.json();
        const status = json.order?.status;
        if (json.dashboard) setData(json.dashboard);
        else await fetchDashboard(true);
        showToast(
          status === 'REJECTED'
            ? `Risk gate blocked ${sig.symbol}: ${json.order.rejection_reason}`
            : `Staged ${sig.symbol} (${qty} qty) for 1-click confirmation`
        );
      } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.detail || `Could not stage ${sig.symbol}`);
      }
    } catch {
      showToast(`Network error while staging ${sig.symbol}`);
    }
  };

  const handleApproveOrder = async (orderId: string) => {
    setBusyOrderId(orderId);
    try {
      const r = await fetch(`/api/orders/${orderId}/approve`, { method: 'POST' });
      if (r.ok) {
        const json = await r.json();
        if (json.dashboard) setData(json.dashboard);
        else await fetchDashboard(true);
        showToast(`Order ${orderId} → ${json.order.status}`);
      } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.detail || 'Could not approve order');
      }
    } catch {
      showToast(`Network error approving order ${orderId}`);
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    setBusyOrderId(orderId);
    try {
      const r = await fetch(`/api/orders/${orderId}/cancel`, { method: 'POST' });
      if (r.ok) {
        const json = await r.json();
        if (json.dashboard) setData(json.dashboard);
        else await fetchDashboard(true);
        showToast(`Order ${orderId} rejected & cancelled`);
      } else {
        const err = await r.json().catch(() => ({}));
        showToast(err.detail || 'Could not reject order');
      }
    } catch {
      showToast(`Network error rejecting order ${orderId}`);
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cfgDraft) return;
    const r = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cfgDraft),
    });
    if (r.ok) {
      const json = await r.json();
      setData(json.dashboard);
      showToast('Risk limits & capital configuration saved to SQLite');
    }
  };

  const handleSnapshotSignals = async () => {
    const r = await fetch('/api/signals/journal/snapshot?limit=8', { method: 'POST' });
    if (r.ok) {
      const json = await r.json();
      setData(json.dashboard);
      showToast(`Logged ${json.logged} signals to SQLite Signal Journal`);
    }
  };

  const handleResetAccount = async () => {
    const r = await fetch('/api/account/reset', { method: 'POST' });
    if (r.ok) {
      const json = await r.json();
      setData(json.dashboard);
      showToast('Paper account reset to initial capital & re-seeded');
    }
  };

  const handleEvaluateAlerts = async () => {
    const r = await fetch('/api/alerts/evaluate?force=true', { method: 'POST' });
    if (r.ok) {
      const json = await r.json();
      setData(json.dashboard);
      showToast(`Evaluated triggers: ${json.fired_count} alert(s) fired & logged`);
    }
  };

  const handleSendTestAlert = async () => {
    const r = await fetch('/api/alerts/test', { method: 'POST' });
    if (r.ok) {
      const json = await r.json();
      setData(json.dashboard);
      const ch = json.delivery?.channels?.join(', ') || 'in_app';
      showToast(`Test alert sent via: ${ch}`);
    }
  };

  const tickerSymbols = ['NIFTY50', 'BANKNIFTY', 'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'TCS', 'LT', 'GOLDBEES'];

  const factorChartData = useMemo(() => {
    if (!data) return [];
    return Object.entries(data.risk.factor_exposures).map(([k, v]) => ({
      factor: k.charAt(0).toUpperCase() + k.slice(1),
      exposure: Number(v.toFixed(2)),
    }));
  }, [data]);

  const sectorChartData = useMemo(() => {
    if (!data) return [];
    return Object.entries(data.risk.sector_exposures)
      .map(([sector, weight]) => ({ sector, weight: Number(weight.toFixed(1)) }))
      .sort((a, b) => b.weight - a.weight);
  }, [data]);

  if (pinLocked) {
    return (
      <PinLockScreen
        onUnlocked={() => {
          setPinLocked(false);
          setLoading(true);
          fetchDashboard().catch(() => setLoading(false));
        }}
      />
    );
  }

  if (loading || !data) {
    return (
      <div style={{ display: 'grid', placeItems: 'center', minHeight: '100vh', color: 'var(--text-secondary)' }}>
        <div style={{ textAlign: 'center' }}>
          <div className="mono" style={{ fontSize: 15, marginBottom: 8, color: 'var(--accent-blue)' }}>
            INITIALIZING QUANT ENGINE
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            Connecting to FastAPI backend & calibrating Indian market covariance matrix...
          </div>
        </div>
      </div>
    );
  }

  const { risk, regime } = data;
  const pendingCount = data.pending_orders.length;

  return (
    <div className="app-shell">
      {/* Top Bar */}
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">Q</div>
          <div>
            <div className="brand-title">QUANT · INDIA</div>
            <div className="brand-sub">Aladdin-Class Risk & Execution Terminal · NSE / NFO / ETF / MCX</div>
          </div>
        </div>

        <form
          style={{ display: 'flex', alignItems: 'center', gap: 6, flex: '0 1 280px', minWidth: 180 }}
          onSubmit={(e) => {
            e.preventDefault();
            const clean = globalSearch.trim().toUpperCase();
            if (clean) {
              setStock360Symbol(clean);
            }
          }}
        >
          <div style={{ position: 'relative', flex: 1 }}>
            <Search size={12} style={{ position: 'absolute', left: 9, top: '50%', transform: 'translateY(-50%)', color: '#64748b' }} />
            <input
              id="global-stock-search"
              type="text"
              list="global-nse-list"
              value={globalSearch}
              onChange={(e) => setGlobalSearch(e.target.value.toUpperCase())}
              placeholder="Search any NSE stock (360°)..."
              style={{
                width: '100%',
                padding: '5px 8px 5px 27px',
                fontSize: 11.5,
                background: '#0f172a',
                border: '1px solid #2c384b',
                borderRadius: 6,
                color: '#f8fafc',
              }}
            />
            <datalist id="global-nse-list">
              {Object.keys(data.quotes).sort().map((sym) => (
                <option key={sym} value={sym} />
              ))}
            </datalist>
          </div>
          <button type="submit" className="btn btn-primary btn-sm" title="Open Stock 360° Decision Brief">
            360°
          </button>
        </form>

        <div className="topbar-meta">
          <span className={`status-chip ${wsConnected ? 'live' : 'warn'}`}>
            <span className="status-dot" />
            {wsConnected ? 'LIVE STREAM' : 'POLLING'}
          </span>
          {data.market_session && (
            <span className={`status-chip ${data.market_session.is_open ? 'live' : ''}`}>
              {data.market_session.label.toUpperCase()}
            </span>
          )}
          <span className="status-chip">
            {data.data_status
              ? `${data.data_status.live_count}/${data.data_status.total_symbols} LIVE NSE`
              : data.data_source.toUpperCase()}
          </span>
          <span className="status-chip">
            INDIA VIX <span className="mono" style={{ color: regime.india_vix > 18 ? 'var(--loss)' : 'var(--text-primary)' }}>{regime.india_vix.toFixed(2)}</span>
          </span>
          <span className={`status-chip ${risk.circuit_breaker_triggered ? 'loss' : 'live'}`}>
            {risk.circuit_breaker_triggered ? 'CIRCUIT BREAKER' : 'RISK GATE CLEAR'}
          </span>
          <button id="btn-sync-nse" className="btn btn-sm" onClick={handleSyncLiveNSE} disabled={syncing}>
            <RefreshCw size={12} /> {syncing ? 'Syncing...' : 'Sync Live NSE'}
          </button>
          <span className="status-chip mono">{data.timestamp_ist}</span>
        </div>
      </header>

      {/* Live Ticker Tape (click any symbol for 360° Decision Brief) */}
      <div className="ticker-tape">
        {tickerSymbols.map((sym) => {
          const q = data.quotes[sym];
          if (!q) return null;
          return (
            <div
              className="ticker-item"
              key={sym}
              style={{ cursor: 'pointer' }}
              title={`Click for ${sym} 360° Analysis & Decision Brief`}
              onClick={() => setStock360Symbol(sym)}
            >
              <span className="ticker-sym">{sym}</span>
              <span className="mono">{q.ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span>
              <span className={`mono ${q.change_pct >= 0 ? 'gain' : 'loss'}`}>{fmtPct(q.change_pct)}</span>
            </div>
          );
        })}
        <div className="ticker-item muted" style={{ marginLeft: 'auto', fontSize: 10.5 }}>
          FEED: {data.data_source.toUpperCase()}
        </div>
      </div>

      {/* Main Workspace */}
      <div className="workspace">
        <aside className="sidebar">
          <button id="nav-overview" className={`nav-btn ${activeTab === 'overview' ? 'active' : ''}`} onClick={() => setActiveTab('overview')}>
            <span className="nav-btn-left"><Activity size={15} /> Command Center</span>
            {pendingCount > 0 && <span className="nav-badge">{pendingCount}</span>}
          </button>
          <button id="nav-charts" className={`nav-btn ${activeTab === 'charts' ? 'active' : ''}`} onClick={() => setActiveTab('charts')}>
            <span className="nav-btn-left"><CandlestickChart size={15} /> Charts & Indicators</span>
          </button>
          <button id="nav-risk" className={`nav-btn ${activeTab === 'risk' ? 'active' : ''}`} onClick={() => setActiveTab('risk')}>
            <span className="nav-btn-left"><ShieldAlert size={15} /> Risk & Stress</span>
          </button>
          <button id="nav-signals" className={`nav-btn ${activeTab === 'signals' ? 'active' : ''}`} onClick={() => setActiveTab('signals')}>
            <span className="nav-btn-left"><TrendingUp size={15} /> Alpha Signals</span>
          </button>
          <button id="nav-options" className={`nav-btn ${activeTab === 'options' ? 'active' : ''}`} onClick={() => setActiveTab('options')}>
            <span className="nav-btn-left"><Layers size={15} /> F&O & Greeks</span>
          </button>
          <button id="nav-optimizer" className={`nav-btn ${activeTab === 'optimizer' ? 'active' : ''}`} onClick={() => setActiveTab('optimizer')}>
            <span className="nav-btn-left"><BarChart3 size={15} /> Optimizer & Backtest</span>
          </button>
          <button id="nav-execution" className={`nav-btn ${activeTab === 'execution' ? 'active' : ''}`} onClick={() => setActiveTab('execution')}>
            <span className="nav-btn-left"><SlidersHorizontal size={15} /> Execution & Limits</span>
          </button>

          <div className="sidebar-footer">
            <div>
              <Cpu size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
              Regime: <strong style={{ color: 'var(--text-primary)' }}>{regime.display_name}</strong>
            </div>
            <div>Target Exposure: <span className="mono">{regime.recommended_exposure_pct}%</span></div>
            {data.iv_metrics && (
              <div>IV Rank: <span className="mono">{data.iv_metrics.iv_rank}%</span> · Pct: <span className="mono">{data.iv_metrics.iv_percentile}%</span></div>
            )}
            {data.auto_scanner && (
              <div>Auto-Scan: <span className="mono">{data.auto_scanner.enabled ? `ON (${data.auto_scanner.runs} runs)` : 'OFF'}</span></div>
            )}
            {data.us_session && (
              <div>US Preview: <span className="mono">{data.us_session.is_open ? 'OPEN' : 'CLOSED'}</span></div>
            )}
            <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 4 }}>
              Paper trading mode active. Not investment advice; markets carry risk.
            </div>
          </div>
        </aside>

        <main className="content">
          {/* OVERVIEW */}
          {activeTab === 'overview' && (
            <>
              <div className="page-header">
                <div>
                  <h1 className="page-title">Portfolio Command Center</h1>
                  <p className="page-sub">{regime.description} · Bias: {regime.strategy_bias}</p>
                </div>
                <div className="controls-row">
                  <button className="btn btn-primary btn-sm" onClick={() => setShowQuickEdit((v) => !v)}>
                    <SlidersHorizontal size={13} /> {showQuickEdit ? 'Close Editor' : 'Edit Capital / Limits'}
                  </button>
                  <button className="btn btn-sm" onClick={() => fetchDashboard(true)} disabled={refreshing}>
                    <RefreshCw size={13} /> {refreshing ? 'Refreshing...' : 'Refresh Snapshot'}
                  </button>
                </div>
              </div>

              {showQuickEdit && cfgDraft && (
                <form
                  className="panel"
                  style={{ marginBottom: 14, borderColor: 'rgba(56, 189, 248, 0.35)' }}
                  onSubmit={async (e) => {
                    await handleSaveSettings(e);
                    setShowQuickEdit(false);
                  }}
                >
                  <div className="panel-header" style={{ marginBottom: 10 }}>
                    <div>
                      <div className="panel-title">Quick Edit Capital & Risk Limits</div>
                      <div className="panel-sub">Change your paper capital (e.g. ₹10,000 starter test) and safety caps instantly</div>
                    </div>
                    <div className="controls-row">
                      {[10000, 25000, 50000, 100000, 1000000].map((amt) => (
                        <button
                          key={amt}
                          type="button"
                          className={`btn btn-sm ${cfgDraft.initial_capital_inr === amt ? 'btn-primary' : ''}`}
                          onClick={() => setCfgDraft({ ...cfgDraft, initial_capital_inr: amt })}
                        >
                          {amt >= 100000 ? `₹${amt / 100000}L` : `₹${(amt / 1000).toFixed(0)}K`}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="controls-row" style={{ flexWrap: 'wrap', gap: 12 }}>
                    <div className="field">
                      <label>Starting Capital (₹)</label>
                      <input
                        type="number"
                        min={1000}
                        step={1000}
                        value={cfgDraft.initial_capital_inr}
                        onChange={(e) => setCfgDraft({ ...cfgDraft, initial_capital_inr: Number(e.target.value) || 10000 })}
                        style={{ width: 140 }}
                      />
                    </div>
                    <div className="field">
                      <label>Max Position (%)</label>
                      <input
                        type="number"
                        min={5}
                        max={100}
                        step={1}
                        value={cfgDraft.max_single_position_pct}
                        onChange={(e) => setCfgDraft({ ...cfgDraft, max_single_position_pct: Number(e.target.value) || 20 })}
                        style={{ width: 100 }}
                      />
                    </div>
                    <div className="field">
                      <label>Max Sector (%)</label>
                      <input
                        type="number"
                        min={10}
                        max={100}
                        step={1}
                        value={cfgDraft.max_sector_exposure_pct}
                        onChange={(e) => setCfgDraft({ ...cfgDraft, max_sector_exposure_pct: Number(e.target.value) || 35 })}
                        style={{ width: 100 }}
                      />
                    </div>
                    <div className="field">
                      <label>Daily Loss Limit (%)</label>
                      <input
                        type="number"
                        min={0.5}
                        max={20}
                        step={0.5}
                        value={cfgDraft.max_daily_loss_pct}
                        onChange={(e) => setCfgDraft({ ...cfgDraft, max_daily_loss_pct: Number(e.target.value) || 2 })}
                        style={{ width: 110 }}
                      />
                    </div>
                    <div className="field">
                      <label>Max Drawdown (%)</label>
                      <input
                        type="number"
                        min={2}
                        max={40}
                        step={1}
                        value={cfgDraft.max_drawdown_limit_pct}
                        onChange={(e) => setCfgDraft({ ...cfgDraft, max_drawdown_limit_pct: Number(e.target.value) || 10 })}
                        style={{ width: 110 }}
                      />
                    </div>
                    <button type="submit" className="btn btn-gain btn-sm" style={{ alignSelf: 'flex-end' }}>
                      <CheckCircle2 size={12} /> Save & Apply
                    </button>
                    <button
                      type="button"
                      className="btn btn-loss btn-sm"
                      style={{ alignSelf: 'flex-end' }}
                      onClick={() => {
                        handleResetAccount();
                        setShowQuickEdit(false);
                      }}
                    >
                      Reset Paper Account
                    </button>
                  </div>
                </form>
              )}

              <section className="kpi-grid">
                <div className="kpi-card">
                  <div className="kpi-label">Portfolio NAV</div>
                  <div className="kpi-value">{fmtINR(risk.nav_inr, true)}</div>
                  <div className={`kpi-sub mono ${risk.total_pnl_inr >= 0 ? 'gain' : 'loss'}`}>
                    {fmtSignedINR(risk.total_pnl_inr)} ({fmtPct(risk.total_pnl_pct)})
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">Day P&L</div>
                  <div className={`kpi-value ${risk.day_pnl_inr >= 0 ? 'gain' : 'loss'}`}>{fmtSignedINR(risk.day_pnl_inr)}</div>
                  <div className="kpi-sub mono">Cash Buffer: {fmtINR(risk.cash_inr, true)}</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">1-Day VaR (99%)</div>
                  <div className="kpi-value warn">{fmtINR(risk.var_99_1d_inr, true)}</div>
                  <div className="kpi-sub mono">{risk.var_99_1d_pct.toFixed(2)}% · CVaR {risk.cvar_99_1d_pct.toFixed(2)}%</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">Sharpe / Sortino</div>
                  <div className="kpi-value">{risk.sharpe_ratio.toFixed(2)}</div>
                  <div className="kpi-sub mono">Sortino {risk.sortino_ratio.toFixed(2)} · β {risk.portfolio_beta.toFixed(2)}</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">Max Drawdown</div>
                  <div className="kpi-value loss">-{risk.max_drawdown_pct.toFixed(2)}%</div>
                  <div className="kpi-sub mono">Vol {risk.portfolio_vol_ann_pct.toFixed(1)}% · Div {risk.diversification_ratio.toFixed(2)}x</div>
                </div>
              </section>

              <div className="grid-2">
                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">Live Equity Curve (Paper NAV)</div>
                      <div className="panel-sub">Real-time mark-to-market trajectory in INR</div>
                    </div>
                    <span className="badge neutral">{regime.label} · {regime.confidence_pct}%</span>
                  </div>
                  <div style={{ width: '100%', height: 260 }}>
                    <ResponsiveContainer>
                      <AreaChart data={data.equity_curve}>
                        <defs>
                          <linearGradient id="navFill" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.25} />
                            <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.01} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                        <XAxis dataKey="idx" stroke="#64748b" fontSize={11} />
                        <YAxis stroke="#64748b" fontSize={11} domain={['auto', 'auto']} tickFormatter={(v) => fmtINR(v, true)} />
                        <Tooltip
                          contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }}
                          formatter={(value: number) => [fmtINR(value), 'NAV']}
                        />
                        <Area type="monotone" dataKey="nav_inr" stroke="#38bdf8" strokeWidth={2} fill="url(#navFill)" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">1-Click Approval Queue</div>
                      <div className="panel-sub">Semi-automated risk-gated trade proposals</div>
                    </div>
                    <span className="badge warn">{pendingCount} PENDING</span>
                  </div>
                  {data.pending_orders.length === 0 ? (
                    <div style={{ color: 'var(--text-muted)', fontSize: 12, padding: '20px 0' }}>
                      No orders waiting. Stage a signal from Alpha Signals tab.
                    </div>
                  ) : (
                    <div className="proposal-list">
                      {data.pending_orders.slice(0, 3).map((ord) => (
                        <div className="proposal-card" key={ord.order_id}>
                          <div className="proposal-top">
                            <div>
                              <span className={`badge ${ord.side === 'BUY' ? 'buy' : 'sell'}`} style={{ marginRight: 7 }}>{ord.side}</span>
                              <strong className="mono">{ord.symbol}</strong>
                              <span className="muted mono" style={{ marginLeft: 8, fontSize: 11 }}>
                                {ord.quantity} qty @ ₹{ord.price.toLocaleString('en-IN')}
                              </span>
                            </div>
                            <span className="mono secondary" style={{ fontSize: 11 }}>{fmtINR(ord.estimated_value)}</span>
                          </div>
                          <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{ord.rationale}</div>
                          <div className="checks-row">
                            {ord.risk_checks.map((c) => (
                              <span key={c.rule} className={`check-pill ${c.passed ? '' : 'fail'}`}>
                                {c.passed ? '✓' : '✕'} {c.rule}
                              </span>
                            ))}
                          </div>
                          <div style={{ display: 'flex', gap: 8, marginTop: 2 }}>
                            <button
                              className="btn btn-gain btn-sm"
                              disabled={busyOrderId === ord.order_id}
                              onClick={() => handleApproveOrder(ord.order_id)}
                            >
                              <CheckCircle2 size={12} /> {busyOrderId === ord.order_id ? 'Executing...' : 'Confirm & Execute'}
                            </button>
                            <button
                              className="btn btn-loss btn-sm"
                              disabled={busyOrderId === ord.order_id}
                              onClick={() => handleCancelOrder(ord.order_id)}
                            >
                              <XCircle size={12} /> {busyOrderId === ord.order_id ? 'Rejecting...' : 'Reject'}
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">Active Holdings & Risk Contribution</div>
                    <div className="panel-sub">Plain-English view of how much money and how much risk each holding adds to your portfolio</div>
                  </div>
                  <span className="mono secondary" style={{ fontSize: 11 }}>
                    Invested: {risk.gross_exposure_pct.toFixed(1)}% · Cash: {(100 - risk.gross_exposure_pct).toFixed(1)}%
                  </span>
                </div>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: 14,
                    padding: '8px 12px',
                    marginBottom: 10,
                    background: 'rgba(15, 23, 42, 0.55)',
                    border: '1px solid var(--border-subtle)',
                    borderRadius: 6,
                    fontSize: 11.5,
                    color: 'var(--text-secondary)',
                  }}
                >
                  <span><strong style={{ color: 'var(--text-primary)' }}>Weight:</strong> % of your total money in this stock</span>
                  <span><strong style={{ color: 'var(--text-primary)' }}>Speed vs Nifty (Beta):</strong> <code>1.0</code> = moves like Nifty, <code>&gt;1.15</code> = aggressive, <code>&lt;0.3</code> = defensive hedge</span>
                  <span><strong style={{ color: 'var(--text-primary)' }}>Risk Share:</strong> % of your total portfolio downside risk (above <code>18%</code> = concentrated)</span>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Symbol</th>
                        <th>Sector</th>
                        <th className="num">Qty</th>
                        <th className="num">Avg Price</th>
                        <th className="num">LTP</th>
                        <th className="num">Value</th>
                        <th className="num" title="Percentage of your total portfolio capital invested in this holding">Weight</th>
                        <th className="num">Unreal. P&amp;L</th>
                        <th className="num" title="Sensitivity vs Nifty 50 (1.0 = moves with Nifty, negative = opposite/hedge)">Beta</th>
                        <th style={{ minWidth: 135 }} title="Component VaR: Share of your total portfolio risk coming from this position">Risk Share</th>
                        <th>Risk Level</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.positions.map((p) => {
                        const isHedge = p.sector === 'Fixed Income' || p.sector === 'Commodities' || p.beta < 0.25;
                        const riskLevel = isHedge
                          ? { label: 'HEDGE', cls: 'pass' }
                          : p.component_var_pct >= 18
                          ? { label: 'HIGH RISK', cls: 'breach' }
                          : p.component_var_pct >= 10
                          ? { label: 'NORMAL', cls: 'warn' }
                          : { label: 'LOW RISK', cls: 'buy' };
                        const barColor = isHedge
                          ? '#22c55e'
                          : p.component_var_pct >= 18
                          ? '#ef4444'
                          : p.component_var_pct >= 10
                          ? '#f59e0b'
                          : '#38bdf8';
                        return (
                          <tr key={p.symbol}>
                            <td><strong className="mono">{p.symbol}</strong></td>
                            <td className="secondary">{p.sector}</td>
                            <td className="num">{p.quantity}</td>
                            <td className="num">₹{p.avg_price.toFixed(2)}</td>
                            <td className="num">₹{p.ltp.toFixed(2)}</td>
                            <td className="num">{fmtINR(p.market_value)}</td>
                            <td className="num">{p.weight_pct.toFixed(1)}%</td>
                            <td className={`num ${p.unrealized_pnl >= 0 ? 'gain' : 'loss'}`}>
                              {fmtSignedINR(p.unrealized_pnl)} ({fmtPct(p.unrealized_pnl_pct, 1)})
                            </td>
                            <td className="num">{p.beta.toFixed(2)}</td>
                            <td>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                                <div style={{ flex: 1, height: 6, background: '#1e293b', borderRadius: 4, overflow: 'hidden' }}>
                                  <div
                                    style={{
                                      width: `${Math.min(100, Math.max(2, p.component_var_pct * 3.5))}%`,
                                      height: '100%',
                                      background: barColor,
                                    }}
                                  />
                                </div>
                                <span className="mono" style={{ fontSize: 11, minWidth: 38, textAlign: 'right' }}>
                                  {p.component_var_pct.toFixed(1)}%
                                </span>
                              </div>
                            </td>
                            <td><span className={`badge ${riskLevel.cls}`}>{riskLevel.label}</span></td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {/* ALADDIN RISK & STRESS */}
          {activeTab === 'risk' && (
            <>
              <div className="page-header">
                <div>
                  <h1 className="page-title">Aladdin Risk & Stress Engine</h1>
                  <p className="page-sub">Parametric, Historical & Monte Carlo VaR, factor decomposition, correlation & India tail-risk shocks</p>
                </div>
              </div>

              <section className="kpi-grid">
                <div className="kpi-card">
                  <div className="kpi-label">VaR 95% (1-Day)</div>
                  <div className="kpi-value">{fmtINR(risk.var_95_1d_inr)}</div>
                  <div className="kpi-sub mono">{risk.var_95_1d_pct.toFixed(2)}% of NAV</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">VaR 99% (Param/Hist)</div>
                  <div className="kpi-value warn">{fmtINR(risk.var_99_1d_inr)}</div>
                  <div className="kpi-sub mono">{risk.var_99_1d_pct.toFixed(2)}% of NAV</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">VaR 99% (Monte Carlo)</div>
                  <div className="kpi-value warn">{fmtINR(risk.var_99_mc_inr)}</div>
                  <div className="kpi-sub mono">5,000 correlated paths ({risk.var_99_mc_pct.toFixed(2)}%)</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">CVaR / Expected Shortfall</div>
                  <div className="kpi-value loss">{fmtINR(risk.cvar_99_1d_inr)}</div>
                  <div className="kpi-sub mono">{risk.cvar_99_1d_pct.toFixed(2)}% tail mean</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">10-Day Regulatory VaR</div>
                  <div className="kpi-value loss">{fmtINR(risk.var_99_10d_inr)}</div>
                  <div className="kpi-sub mono">√10 scaled Basel metric</div>
                </div>
              </section>

              <div className="grid-equal">
                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">Factor Exposures</div>
                      <div className="panel-sub">Net portfolio tilts (Market, Momentum, Quality, Value, Size, Rates)</div>
                    </div>
                  </div>
                  <div style={{ width: '100%', height: 240 }}>
                    <ResponsiveContainer>
                      <BarChart data={factorChartData}>
                        <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                        <XAxis dataKey="factor" stroke="#9aa8bd" fontSize={11} />
                        <YAxis stroke="#64748b" fontSize={11} />
                        <ReferenceLine y={0} stroke="#475569" />
                        <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }} />
                        <Bar dataKey="exposure" radius={[3, 3, 0, 0]}>
                          {factorChartData.map((entry) => (
                            <Cell key={entry.factor} fill={entry.exposure >= 0 ? '#38bdf8' : '#f43f5e'} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">Sector Concentration vs Cap</div>
                      <div className="panel-sub">Policy cap: {data.config.max_sector_exposure_pct}% per sector</div>
                    </div>
                  </div>
                  <div style={{ width: '100%', height: 240 }}>
                    <ResponsiveContainer>
                      <BarChart data={sectorChartData} layout="vertical">
                        <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                        <XAxis type="number" stroke="#64748b" fontSize={11} unit="%" />
                        <YAxis type="category" dataKey="sector" stroke="#9aa8bd" fontSize={11} width={92} />
                        <ReferenceLine x={data.config.max_sector_exposure_pct} stroke="#f59e0b" strokeDasharray="4 4" />
                        <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }} />
                        <Bar dataKey="weight" fill="#10b981" radius={[0, 3, 3, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header" style={{ flexWrap: 'wrap', gap: 10 }}>
                  <div>
                    <div className="panel-title">Global Event, Geopolitical & Macro Stress Lab (12 Scenarios)</div>
                    <div className="panel-sub">Click any scenario row to inspect affected sectors, historical analog, hedge offsets, and action playbook</div>
                  </div>
                  <div className="controls-row" style={{ flexWrap: 'wrap', gap: 5 }}>
                    {['All', 'Trade / Tariffs', 'Geopolitics', 'Political', 'Macro', 'Credit', 'Historical', 'Volatility'].map((cat) => (
                      <button
                        key={cat}
                        type="button"
                        className={`btn btn-sm ${stressCategory === cat ? 'btn-primary' : ''}`}
                        onClick={() => setStressCategory(cat)}
                      >
                        {cat}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Scenario &amp; Event Detail</th>
                        <th>Category</th>
                        <th>Odds / Horizon</th>
                        <th className="num">Nifty Shock</th>
                        <th className="num">VIX</th>
                        <th className="num">Portfolio Impact</th>
                        <th className="num">Impact %</th>
                        <th>Worst Drag</th>
                        <th>Best Hedge</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.stress_tests
                        .filter((sc) => stressCategory === 'All' || sc.category === stressCategory)
                        .map((sc) => {
                          const isOpen = expandedStressId === sc.id;
                          return (
                            <React.Fragment key={sc.id}>
                              <tr
                                onClick={() => setExpandedStressId(isOpen ? null : sc.id)}
                                style={{ cursor: 'pointer', background: isOpen ? 'rgba(56, 189, 248, 0.06)' : undefined }}
                              >
                                <td>
                                  <div style={{ fontWeight: 600 }}>
                                    {isOpen ? '▾ ' : '▸ '}{sc.name}
                                  </div>
                                  <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{sc.description}</div>
                                </td>
                                <td><span className="badge neutral">{sc.category}</span></td>
                                <td style={{ fontSize: 10.5 }}>
                                  <div style={{ color: sc.probability_tier === 'Elevated' ? '#fbbf24' : 'var(--text-secondary)', fontWeight: 600 }}>
                                    {sc.probability_tier || 'Medium'}
                                  </div>
                                  <div className="muted">{sc.duration_est || '2–6 Weeks'}</div>
                                </td>
                                <td className="num loss">{fmtPct(sc.nifty_shock_pct, 1)}</td>
                                <td className="num warn">+{sc.vix_shock_pts}</td>
                                <td className={`num ${sc.portfolio_impact_inr >= 0 ? 'gain' : 'loss'}`}>{fmtSignedINR(sc.portfolio_impact_inr)}</td>
                                <td className={`num ${sc.portfolio_impact_pct >= 0 ? 'gain' : 'loss'}`}>{fmtPct(sc.portfolio_impact_pct)}</td>
                                <td><span className="mono">{sc.worst_position}</span> <span className="loss mono" style={{ fontSize: 10.5 }}>({fmtINR(sc.worst_position_impact_inr, true)})</span></td>
                                <td><span className="mono">{sc.best_hedge}</span> <span className="gain mono" style={{ fontSize: 10.5 }}>({fmtSignedINR(sc.best_hedge_impact_inr)})</span></td>
                                <td>
                                  <span className={`badge ${sc.survival_status === 'PASS' ? 'pass' : sc.survival_status === 'WARNING' ? 'warn' : 'breach'}`}>
                                    {sc.survival_status}
                                  </span>
                                </td>
                              </tr>
                              {isOpen && (
                                <tr style={{ background: 'rgba(15, 23, 42, 0.72)' }}>
                                  <td colSpan={10} style={{ padding: '12px 16px' }}>
                                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1.6fr', gap: 14, fontSize: 11.5 }}>
                                      <div>
                                        <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#f87171', fontWeight: 700, marginBottom: 4 }}>
                                          Most Impacted Sectors
                                        </div>
                                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                                          {(sc.affected_sectors || []).map((s) => (
                                            <span key={s} className="badge breach">{s}</span>
                                          ))}
                                        </div>
                                        <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#4ade80', fontWeight: 700, margin: '8px 0 4px' }}>
                                          Defensive / Hedge Sectors
                                        </div>
                                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                                          {(sc.beneficiary_sectors || []).map((s) => (
                                            <span key={s} className="badge pass">{s}</span>
                                          ))}
                                        </div>
                                      </div>
                                      <div>
                                        <div style={{ fontSize: 10, textTransform: 'uppercase', color: 'var(--text-muted)', fontWeight: 700, marginBottom: 4 }}>
                                          Historical Analog &amp; Rate Shock
                                        </div>
                                        <div style={{ color: 'var(--text-primary)', marginBottom: 6 }}>
                                          {sc.historical_analog || 'Comparable global risk-off event'}
                                        </div>
                                        <div className="mono muted" style={{ fontSize: 11 }}>
                                          Rate Move: {sc.rate_shock_bps >= 0 ? `+${sc.rate_shock_bps}` : sc.rate_shock_bps} bps · Duration: {sc.duration_est || '2–6 Weeks'}
                                        </div>
                                      </div>
                                      <div>
                                        <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#38bdf8', fontWeight: 700, marginBottom: 4 }}>
                                          Recommended Portfolio Playbook
                                        </div>
                                        <div style={{ color: '#e2e8f0', lineHeight: 1.5 }}>
                                          {sc.playbook || 'Tighten stop-losses, keep sector caps below 35%, and hold GOLDBEES / cash buffer.'}
                                        </div>
                                      </div>
                                    </div>
                                  </td>
                                </tr>
                              )}
                            </React.Fragment>
                          );
                        })}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">Cross-Asset Correlation Matrix</div>
                    <div className="panel-sub">Verify hedge independence (e.g., GOLDBEES vs Nifty / Banks)</div>
                  </div>
                </div>
                <div
                  className="heatmap"
                  style={{ gridTemplateColumns: `80px repeat(${data.correlation.symbols.length}, minmax(60px, 1fr))` }}
                >
                  <div />
                  {data.correlation.symbols.map((s) => (
                    <div className="heat-label" key={`h-${s}`}>{s.slice(0, 6)}</div>
                  ))}
                  {data.correlation.matrix.map((row, i) => (
                    <React.Fragment key={`r-${i}`}>
                      <div className="heat-label" style={{ justifyContent: 'flex-start' }}>{data.correlation.symbols[i]}</div>
                      {row.map((val, j) => (
                        <div className="heat-cell" key={`c-${i}-${j}`} style={{ background: corrColor(val) }}>
                          {val.toFixed(2)}
                        </div>
                      ))}
                    </React.Fragment>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* CHARTS & INDICATORS */}
          {activeTab === 'charts' && (
            <ChartsAndIndicators
              symbols={data.signals.map((s) => s.symbol)}
              signals={data.signals}
              initialSymbol={chartSymbol}
              onToast={showToast}
              onOrderStaged={async (sym, side, qty, sl, tgt) => {
                const r = await fetch('/api/orders', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    symbol: sym,
                    side,
                    quantity: qty,
                    stop_loss: sl,
                    target: tgt,
                    rationale: `Staged from Charts & Indicators (${sym})`,
                    execute_immediately: false,
                  }),
                });
                if (r.ok) {
                  const json = await r.json();
                  showToast(
                    json.order?.status === 'REJECTED'
                      ? `Risk gate blocked ${sym}: ${json.order.rejection_reason}`
                      : `Staged ${side} ${qty} ${sym} for 1-click confirmation`
                  );
                  await fetchDashboard();
                }
              }}
            />
          )}

          {/* ALPHA SIGNALS */}
          {activeTab === 'signals' && (
            <>
              <div className="page-header">
                <div>
                  <h1 className="page-title">7-Gate High-Conviction Alpha Signals</h1>
                  <p className="page-sub">
                    Supertrend + MACD + RSI + ADX/OBV + R:R ≥ 2.0 + Regime + Cost-Adjusted EV · Regime: {regime.display_name}
                  </p>
                </div>
                <div className="controls-row">
                  <label className="toggle-pill">
                    <input type="checkbox" checked={onlyAPlus} onChange={(e) => setOnlyAPlus(e.target.checked)} />
                    A+ / A Only (Filter Noise)
                  </label>
                  <label className="toggle-pill">
                    <input type="checkbox" checked={only10kSignals} onChange={(e) => setOnly10kSignals(e.target.checked)} />
                    ₹10K Friendly Only
                  </label>
                </div>
              </div>

              {/* Top Trigger Suggestions — Plain-English Shortlist */}
              {(() => {
                const topSuggestions = data.signals
                  .filter((s) => s.conviction_tier === 'A+_TRIGGER' && (only10kSignals ? s.affordable_10k !== false : true))
                  .sort((a, b) => (b.expected_value_inr ?? 0) - (a.expected_value_inr ?? 0))
                  .slice(0, 3);
                const highVix = regime.india_vix >= 20;
                return (
                  <div className="panel" style={{ marginBottom: 14, borderColor: topSuggestions.length > 0 && !highVix ? 'rgba(34, 197, 94, 0.35)' : 'rgba(245, 158, 11, 0.35)' }}>
                    <div className="panel-header" style={{ marginBottom: 10 }}>
                      <div>
                        <div className="panel-title">Top Trigger Suggestions (Actionable Shortlist)</div>
                        <div className="panel-sub">
                          {highVix
                            ? `India VIX is elevated (${regime.india_vix.toFixed(1)}) — reduce size to 0.5x or stay defensive.`
                            : topSuggestions.length > 0
                            ? `Best ${topSuggestions.length} A+ setups right now ranked by net EV after Indian fees · Always verify chart before confirming.`
                            : 'No high-conviction A+ trigger right now — staying in cash is a valid position.'}
                        </div>
                      </div>
                      <span className={`badge ${topSuggestions.length > 0 && !highVix ? 'buy' : 'warn'}`}>
                        {topSuggestions.length > 0 ? `${topSuggestions.length} A+ READY` : 'WAIT / CASH'}
                      </span>
                    </div>
                    {topSuggestions.length > 0 && (
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>
                        {topSuggestions.map((sig, idx) => {
                          const qty = sig.suggested_qty > 0 ? sig.suggested_qty : 1;
                          const estCapital = qty * sig.ltp;
                          return (
                            <div
                              key={sig.signal_id}
                              style={{
                                background: 'rgba(15, 23, 42, 0.65)',
                                border: '1px solid var(--border-subtle)',
                                borderRadius: 8,
                                padding: 12,
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 6,
                              }}
                            >
                              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                <div>
                                  <span className="badge buy" style={{ marginRight: 6 }}>#{idx + 1} {sig.action}</span>
                                  <strong className="mono">{sig.symbol}</strong>
                                </div>
                                <span className="mono gain" style={{ fontSize: 12, fontWeight: 700 }}>
                                  {sig.gates_passed ?? 0}/{sig.gates_total ?? 7} · {Math.round(sig.win_prob_pct ?? 50)}% Win
                                </span>
                              </div>
                              <div style={{ fontSize: 11.2, color: 'var(--text-secondary)', lineHeight: 1.4 }}>
                                <strong>Why triggered:</strong> {sig.gates_passed ?? 0}/{sig.gates_total ?? 7} gates passed · Supertrend{' '}
                                <span className={sig.supertrend_dir === 'BULL' ? 'gain' : 'loss'}>{sig.supertrend_dir ?? 'BULL'}</span> · ADX{' '}
                                {(sig.adx_14 ?? 20).toFixed(1)} · R:R {sig.risk_reward.toFixed(1)}x
                              </div>
                              <div className="mono" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 6, fontSize: 11, background: 'rgba(2, 6, 23, 0.5)', padding: '6px 8px', borderRadius: 5 }}>
                                <div><span className="muted">Entry</span><div>₹{sig.ltp.toFixed(2)}</div></div>
                                <div><span className="muted">SL</span><div className="loss">₹{sig.stop_loss.toFixed(2)}</div></div>
                                <div><span className="muted">Target</span><div className="gain">₹{sig.target.toFixed(2)}</div></div>
                              </div>
                              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }} className="mono">
                                <span className="secondary">Qty: {qty} (~{fmtINR(estCapital, true)})</span>
                                <span className="gain">Net EV: {fmtSignedINR(sig.expected_value_inr ?? 0)}</span>
                              </div>
                              <div style={{ display: 'flex', gap: 6, marginTop: 2 }}>
                                <button className="btn btn-primary btn-sm" style={{ flex: 1 }} onClick={() => handleStageSignal(sig)}>
                                  Stage Trade
                                </button>
                                <button
                                  className="btn btn-sm"
                                  onClick={() => {
                                    setChartSymbol(sig.symbol);
                                    setActiveTab('charts');
                                  }}
                                >
                                  Inspect Chart
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })()}

              <div className="panel">
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Symbol</th>
                        <th>Conviction</th>
                        <th className="num">Gates</th>
                        <th className="num">Win%</th>
                        <th className="num">EV (Net)</th>
                        <th className="num">LTP</th>
                        <th className="num">SL</th>
                        <th className="num">Target</th>
                        <th className="num">ST</th>
                        <th className="num">ADX</th>
                        <th className="num">Qty</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.signals
                        .filter((sig) =>
                          onlyAPlus ? sig.conviction_tier === 'A+_TRIGGER' || sig.conviction_tier === 'A_WATCH' : true
                        )
                        .filter((sig) => (only10kSignals ? sig.affordable_10k !== false : true))
                        .map((sig) => (
                          <tr key={sig.signal_id}>
                            <td>
                              <div className="mono" style={{ fontWeight: 600 }}>{sig.symbol}</div>
                              <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                                {sig.sector} · {sig.horizon}
                              </div>
                            </td>
                            <td>
                              <span
                                className={`badge ${
                                  sig.conviction_tier === 'A+_TRIGGER'
                                    ? 'buy'
                                    : sig.conviction_tier === 'A_WATCH'
                                    ? 'warn'
                                    : sig.conviction_tier === 'FILTERED_OUT'
                                    ? 'sell'
                                    : 'neutral'
                                }`}
                                title={sig.filter_reasons?.join(' | ') || sig.rationale}
                              >
                                {sig.conviction_tier === 'A+_TRIGGER'
                                  ? 'A+ WHATSAPP'
                                  : sig.conviction_tier || sig.action}
                              </span>
                            </td>
                            <td className="num">
                              <strong>{sig.gates_passed ?? 0}/{sig.gates_total ?? 7}</strong>
                            </td>
                            <td className="num">{(sig.win_prob_pct ?? 50).toFixed(0)}%</td>
                            <td className={`num ${(sig.expected_value_inr ?? 0) >= 0 ? 'gain' : 'loss'}`}>
                              {(sig.expected_value_inr ?? 0) >= 0 ? '+' : ''}₹{(sig.expected_value_inr ?? 0).toFixed(0)}
                            </td>
                            <td className="num">₹{sig.ltp.toFixed(2)}</td>
                            <td className="num loss">₹{sig.stop_loss.toFixed(2)}</td>
                            <td className="num gain">₹{sig.target.toFixed(2)}</td>
                            <td className={`num ${sig.supertrend_dir === 'BULL' ? 'gain' : 'loss'}`}>
                              {sig.supertrend_dir || '—'}
                            </td>
                            <td className="num">{(sig.adx_14 ?? 20).toFixed(1)}</td>
                            <td className="num">{sig.suggested_qty}</td>
                            <td>
                              <div style={{ display: 'flex', gap: 5 }}>
                                <button
                                  className="btn btn-primary btn-sm"
                                  onClick={() => handleStageSignal(sig)}
                                  disabled={sig.action === 'AVOID'}
                                >
                                  Stage
                                </button>
                                <button
                                  className="btn btn-sm"
                                  title="Open Chart & Indicators"
                                  onClick={() => {
                                    setChartSymbol(sig.symbol);
                                    setActiveTab('charts');
                                  }}
                                >
                                  <CandlestickChart size={12} />
                                </button>
                                <button
                                  className="btn btn-gain btn-sm"
                                  title="Share trigger to WhatsApp"
                                  onClick={async () => {
                                    const r = await fetch(`/api/alerts/wa-link?symbol=${sig.symbol}`);
                                    if (r.ok) {
                                      const j = await r.json();
                                      window.open(j.wa_link, '_blank', 'noopener,noreferrer');
                                    }
                                  }}
                                >
                                  <MessageCircle size={12} />
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
                {onlyAPlus &&
                  data.signals.filter((s) => s.conviction_tier === 'A+_TRIGGER' || s.conviction_tier === 'A_WATCH').length === 0 && (
                    <div style={{ padding: '14px 4px', color: 'var(--text-muted)', fontSize: 12 }}>
                      No stocks pass 5+/7 profitability gates right now — QUANT is protecting your capital by staying patient. Toggle off <strong>A+ / A Only</strong> to inspect filtered setups and see why each was blocked.
                    </div>
                  )}
              </div>

              <div className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">Intraday Opportunity Scanner</div>
                    <div className="panel-sub">Volatility expansion, breakout momentum & mean-reversion Z-score extremes (₹0 free feed)</div>
                  </div>
                  <button className="btn btn-sm" onClick={() => loadScanner()}>
                    <RefreshCw size={12} /> Rescan
                  </button>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Symbol</th>
                        <th>Setup</th>
                        <th>Bias</th>
                        <th className="num">Heat</th>
                        <th className="num">Day %</th>
                        <th className="num">5D %</th>
                        <th className="num">Z(20)</th>
                        <th className="num">Vol 5/20</th>
                        <th className="num">Range/ATR</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scannerRows.slice(0, 10).map((row) => (
                        <tr key={row.symbol}>
                          <td className="mono"><strong>{row.symbol}</strong></td>
                          <td className="secondary">{row.setup.replace(/_/g, ' ')}</td>
                          <td>
                            <span className={`badge ${row.bias.includes('BULL') || row.bias.includes('LONG') ? 'buy' : row.bias.includes('TRIM') ? 'sell' : 'neutral'}`}>
                              {row.bias}
                            </span>
                          </td>
                          <td className="num warn"><strong>{row.heat_score.toFixed(1)}</strong></td>
                          <td className={`num ${row.day_change_pct >= 0 ? 'gain' : 'loss'}`}>{fmtPct(row.day_change_pct)}</td>
                          <td className={`num ${row.ret_5d_pct >= 0 ? 'gain' : 'loss'}`}>{fmtPct(row.ret_5d_pct)}</td>
                          <td className="num">{row.z_score_20 >= 0 ? '+' : ''}{row.z_score_20.toFixed(2)}</td>
                          <td className="num">{row.vol_ratio_5_20.toFixed(2)}x</td>
                          <td className="num">{row.range_expansion.toFixed(2)}x</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {/* F&O OPTIONS & GREEKS */}
          {activeTab === 'options' && (
            <>
              <div className="page-header" style={{ flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <h1 className="page-title">F&O Options Chain & Greeks</h1>
                  <p className="page-sub">Search any NSE stock or index · Black-Scholes-Merton Greeks, IV skew &amp; payoff simulator</p>
                </div>
                <div className="controls-row" style={{ flexWrap: 'wrap', gap: 8 }}>
                  <form
                    className="controls-row"
                    style={{ gap: 6 }}
                    onSubmit={(e) => {
                      e.preventDefault();
                      const clean = optSearch.trim().toUpperCase();
                      if (clean) {
                        setOptSymbol(clean);
                        showToast(`Loading option chain for ${clean}...`);
                      }
                    }}
                  >
                    <div className="field">
                      <label>Search Stock / Scrip</label>
                      <input
                        type="text"
                        list="fo-scrip-list"
                        value={optSearch}
                        onChange={(e) => setOptSearch(e.target.value.toUpperCase())}
                        placeholder="e.g. RELIANCE, TCS, NIFTY50"
                        style={{ width: 175 }}
                      />
                      <datalist id="fo-scrip-list">
                        {Object.keys(data.quotes).sort().map((sym) => (
                          <option key={sym} value={sym} />
                        ))}
                      </datalist>
                    </div>
                    <button type="submit" className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-end' }}>
                      Load
                    </button>
                  </form>
                  <div className="field">
                    <label>DTE (Days)</label>
                    <input type="number" min={1} max={60} value={optDte} onChange={(e) => setOptDte(Number(e.target.value) || 7)} style={{ width: 72 }} />
                  </div>
                  <div className="field">
                    <label>Payoff Strategy</label>
                    <select value={optStrategy} onChange={(e) => setOptStrategy(e.target.value as typeof optStrategy)}>
                      <option value="short_strangle">Short Strangle</option>
                      <option value="iron_condor">Iron Condor</option>
                      <option value="bull_call_spread">Bull Call Spread</option>
                    </select>
                  </div>
                  <button className="btn btn-sm" style={{ alignSelf: 'flex-end' }} onClick={() => loadOptionChainAndPayoff()}>
                    <RefreshCw size={12} /> Recalculate
                  </button>
                </div>
              </div>

              <div className="controls-row" style={{ marginBottom: 12, flexWrap: 'wrap', gap: 6 }}>
                <span className="muted" style={{ fontSize: 11, marginRight: 4 }}>Quick Scrips:</span>
                {['NIFTY50', 'BANKNIFTY', 'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'TCS', 'INFY', 'SBIN', 'TATASTEEL'].map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    className={`btn btn-sm ${optSymbol === sym ? 'btn-primary' : ''}`}
                    onClick={() => {
                      setOptSymbol(sym);
                      setOptSearch(sym);
                    }}
                  >
                    {sym}
                  </button>
                ))}
              </div>

              {payoff && (
                <div className="grid-2">
                  <div className="panel">
                    <div className="panel-header">
                      <div>
                        <div className="panel-title">Expiry Payoff Curve · {optStrategy.replace(/_/g, ' ').toUpperCase()}</div>
                        <div className="panel-sub">Spot ₹{payoff.spot.toLocaleString('en-IN')} · Lot Size {payoff.lot_size} · Breakevens: {payoff.breakevens.join(', ') || '—'}</div>
                      </div>
                    </div>
                    <div style={{ width: '100%', height: 240 }}>
                      <ResponsiveContainer>
                        <LineChart data={payoff.curve}>
                          <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                          <XAxis dataKey="underlying" stroke="#64748b" fontSize={11} />
                          <YAxis stroke="#64748b" fontSize={11} tickFormatter={(v) => fmtINR(v, true)} />
                          <ReferenceLine y={0} stroke="#64748b" />
                          <Tooltip
                            contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }}
                            formatter={(v: number) => [fmtINR(v), 'Expiry P&L']}
                          />
                          <Line type="monotone" dataKey="pnl_inr" stroke="#10b981" strokeWidth={2} dot={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="panel">
                    <div className="panel-header">
                      <div className="panel-title">Strategy Net Greeks</div>
                      {chain && <span className="badge neutral">PCR(OI): {chain.pcr_oi}</span>}
                    </div>
                    <div className="kpi-grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
                      <div className="kpi-card">
                        <div className="kpi-label">Net Delta</div>
                        <div className="kpi-value">{payoff.net_greeks.delta.toFixed(2)}</div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Net Theta / Day</div>
                        <div className={`kpi-value ${payoff.net_greeks.theta_per_day >= 0 ? 'gain' : 'loss'}`}>
                          {fmtSignedINR(payoff.net_greeks.theta_per_day)}
                        </div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Net Vega / 1% IV</div>
                        <div className="kpi-value">{fmtSignedINR(payoff.net_greeks.vega_per_1pct)}</div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Max Profit / Loss</div>
                        <div className="kpi-sub mono gain">Max: {fmtINR(payoff.max_profit_inr, true)}</div>
                        <div className="kpi-sub mono loss">Min: {fmtINR(payoff.max_loss_inr, true)}</div>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {chain?.skew_series && chain.skew_series.length > 0 && (
                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">Volatility Smile & Put-Call IV Skew ({chain.symbol})</div>
                      <div className="panel-sub">Call IV % vs Put IV % across strikes · Max Pain: {chain.max_pain_strike} · Base IV: {chain.base_iv_pct}%</div>
                    </div>
                  </div>
                  <div style={{ width: '100%', height: 220 }}>
                    <ResponsiveContainer>
                      <LineChart data={chain.skew_series}>
                        <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                        <XAxis dataKey="strike" stroke="#64748b" fontSize={11} />
                        <YAxis stroke="#64748b" fontSize={11} unit="%" domain={['auto', 'auto']} />
                        <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }} />
                        <Line type="monotone" dataKey="ce_iv_pct" name="Call IV %" stroke="#10b981" strokeWidth={2} dot={false} />
                        <Line type="monotone" dataKey="pe_iv_pct" name="Put IV %" stroke="#f43f5e" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {chain && (
                <div className="panel">
                  <div className="panel-header">
                    <div className="panel-title">{chain.symbol} Option Chain (ATM {chain.atm_strike})</div>
                    <div className="panel-sub">Base IV {chain.base_iv_pct}% · DTE {chain.days_to_expiry}d</div>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th className="num">CE OI</th>
                          <th className="num">CE IV</th>
                          <th className="num">CE Δ</th>
                          <th className="num">CE LTP</th>
                          <th className="num" style={{ color: 'var(--accent-blue)' }}>STRIKE</th>
                          <th className="num">PE LTP</th>
                          <th className="num">PE Δ</th>
                          <th className="num">PE IV</th>
                          <th className="num">PE OI</th>
                        </tr>
                      </thead>
                      <tbody>
                        {chain.chain.map((r) => (
                          <tr key={r.strike} className={r.is_atm ? 'row-atm' : ''}>
                            <td className="num secondary">{(r.ce_oi / 1e5).toFixed(1)}L</td>
                            <td className="num">{r.ce_iv_pct.toFixed(1)}%</td>
                            <td className="num">{r.ce_delta.toFixed(2)}</td>
                            <td className="num gain">₹{r.ce_price.toFixed(1)}</td>
                            <td className="num" style={{ fontWeight: 700, color: r.is_atm ? 'var(--accent-blue)' : 'var(--text-primary)' }}>
                              {r.strike}{r.is_atm ? ' ★' : ''}
                            </td>
                            <td className="num loss">₹{r.pe_price.toFixed(1)}</td>
                            <td className="num">{r.pe_delta.toFixed(2)}</td>
                            <td className="num">{r.pe_iv_pct.toFixed(1)}%</td>
                            <td className="num secondary">{(r.pe_oi / 1e5).toFixed(1)}L</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}

          {/* OPTIMIZER & BACKTEST */}
          {activeTab === 'optimizer' && (
            <>
              <div className="page-header">
                <div>
                  <h1 className="page-title">Portfolio Optimizer & Strategy Backtester</h1>
                  <p className="page-sub">Constrained SciPy optimization & no-lookahead walk-forward backtests with Indian STT/slippage</p>
                </div>
              </div>

              <div className="grid-equal">
                <div className="panel">
                  <div className="panel-header">
                    <div className="panel-title">Portfolio Optimizer</div>
                    <div className="controls-row">
                      <select value={optMethod} onChange={(e) => setOptMethod(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '4px 8px', fontSize: 12 }}>
                        <option value="max_sharpe">Max Sharpe</option>
                        <option value="risk_parity">Risk Parity</option>
                        <option value="min_variance">Min Variance</option>
                        <option value="equal_weight">Equal Weight</option>
                      </select>
                      <button className="btn btn-primary btn-sm" onClick={runOptimizerAction}>
                        <Play size={11} /> Optimize
                      </button>
                    </div>
                  </div>
                  {optResult && (
                    <>
                      <div className="controls-row" style={{ marginBottom: 12, gap: 18 }}>
                        <span className="mono secondary">Exp. Return: <strong className="gain">{fmtPct(optResult.expected_return_pct, 1)}</strong></span>
                        <span className="mono secondary">Vol: <strong>{optResult.expected_vol_pct.toFixed(1)}%</strong></span>
                        <span className="mono secondary">Sharpe: <strong style={{ color: 'var(--accent-blue)' }}>{optResult.expected_sharpe.toFixed(2)}</strong></span>
                        <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                          Max Wt: <input type="number" step={0.05} min={0.1} max={0.5} value={optMaxWt} onChange={(e) => setOptMaxWt(Number(e.target.value) || 0.25)} style={{ width: 58, background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 4, padding: '2px 5px' }} />
                        </label>
                      </div>
                      <div className="table-wrap">
                        <table>
                          <thead>
                            <tr>
                              <th>Symbol</th>
                              <th>Sector</th>
                              <th className="num">Weight</th>
                              <th className="num">Risk Share</th>
                              <th className="num">Exp. Ret</th>
                            </tr>
                          </thead>
                          <tbody>
                            {optResult.allocations.filter((a) => a.weight_pct > 0.2).map((a) => (
                              <tr key={a.symbol}>
                                <td className="mono"><strong>{a.symbol}</strong></td>
                                <td className="secondary">{a.sector}</td>
                                <td className="num gain">{a.weight_pct.toFixed(1)}%</td>
                                <td className="num warn">{a.risk_contribution_pct.toFixed(1)}%</td>
                                <td className="num">{fmtPct(a.expected_return_pct, 1)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <div className="panel-title">Walk-Forward Backtest vs NIFTY 50</div>
                    <div className="controls-row">
                      <select value={btStrategy} onChange={(e) => setBtStrategy(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '4px 8px', fontSize: 12 }}>
                        <option value="momentum_rotation">Momentum Rotation</option>
                        <option value="risk_parity">Risk Parity</option>
                        <option value="mean_reversion">Mean Reversion</option>
                      </select>
                      <button className="btn btn-primary btn-sm" onClick={runBacktestAction}>
                        <Play size={11} /> Run
                      </button>
                    </div>
                  </div>
                  {btResult && (
                    <>
                      <div className="kpi-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', marginBottom: 12 }}>
                        <div className="kpi-card">
                          <div className="kpi-label">CAGR / Alpha</div>
                          <div className={`kpi-value ${btResult.cagr_pct >= 0 ? 'gain' : 'loss'}`} style={{ fontSize: 15 }}>{fmtPct(btResult.cagr_pct, 1)}</div>
                          <div className="kpi-sub mono">α {fmtPct(btResult.alpha_pct, 1)}</div>
                        </div>
                        <div className="kpi-card">
                          <div className="kpi-label">Sharpe / Max DD</div>
                          <div className="kpi-value" style={{ fontSize: 15 }}>{btResult.sharpe_ratio.toFixed(2)}</div>
                          <div className="kpi-sub mono loss">-{btResult.max_drawdown_pct.toFixed(1)}% DD</div>
                        </div>
                        <div className="kpi-card">
                          <div className="kpi-label">STT & Costs</div>
                          <div className="kpi-value warn" style={{ fontSize: 15 }}>{fmtINR(btResult.total_costs_inr, true)}</div>
                          <div className="kpi-sub mono">{btResult.trade_count} trades · {btResult.win_rate_pct}% win</div>
                        </div>
                      </div>
                      <div style={{ width: '100%', height: 220 }}>
                        <ResponsiveContainer>
                          <LineChart data={btResult.curve}>
                            <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                            <XAxis dataKey="date" stroke="#64748b" fontSize={10} hide />
                            <YAxis stroke="#64748b" fontSize={11} domain={['auto', 'auto']} tickFormatter={(v) => fmtINR(v, true)} />
                            <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }} formatter={(v: number) => fmtINR(v)} />
                            <Line type="monotone" dataKey="strategy_inr" name="Strategy" stroke="#10b981" strokeWidth={2} dot={false} />
                            <Line type="monotone" dataKey="benchmark_inr" name="NIFTY 50" stroke="#64748b" strokeWidth={1.5} dot={false} />
                          </LineChart>
                        </ResponsiveContainer>
                      </div>
                      <div className="controls-row" style={{ marginTop: 10 }}>
                        <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                          Lookback: <input type="number" min={5} max={90} value={btLookback} onChange={(e) => setBtLookback(Number(e.target.value) || 20)} style={{ width: 56, background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 4, padding: '2px 5px' }} />
                        </label>
                        <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                          Top N: <input type="number" min={2} max={10} value={btTopN} onChange={(e) => setBtTopN(Number(e.target.value) || 4)} style={{ width: 50, background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 4, padding: '2px 5px' }} />
                        </label>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <SevenGateBacktestPanel
                symbols={data.signals.map((s) => s.symbol)}
                onToast={showToast}
              />
            </>
          )}

          {/* EXECUTION, BROKERS & RISK LIMITS */}
          {activeTab === 'execution' && (
            <>
              <div className="page-header">
                <div>
                  <h1 className="page-title">Execution Ledger, Brokers & Risk Settings</h1>
                  <p className="page-sub">Configurable capital, circuit breakers, Indian tax audit trail & live broker adapters</p>
                </div>
              </div>

              {cfgDraft && (
                <form className="panel" onSubmit={handleSaveSettings}>
                  <div className="panel-header">
                    <div className="panel-title">Configurable Capital & Aladdin Risk Limits</div>
                    <button type="submit" className="btn btn-primary btn-sm">Save & Apply Limits</button>
                  </div>
                  <div className="controls-row">
                    <div className="field">
                      <label>Capital (INR)</label>
                      <input type="number" min={50000} step={50000} value={cfgDraft.initial_capital_inr} onChange={(e) => setCfgDraft({ ...cfgDraft, initial_capital_inr: Number(e.target.value) })} />
                    </div>
                    <div className="field">
                      <label>Max Daily Loss (%)</label>
                      <input type="number" step={0.5} min={0.5} max={15} value={cfgDraft.max_daily_loss_pct} onChange={(e) => setCfgDraft({ ...cfgDraft, max_daily_loss_pct: Number(e.target.value) })} style={{ width: 100 }} />
                    </div>
                    <div className="field">
                      <label>Max Drawdown (%)</label>
                      <input type="number" step={1} min={2} max={40} value={cfgDraft.max_drawdown_limit_pct} onChange={(e) => setCfgDraft({ ...cfgDraft, max_drawdown_limit_pct: Number(e.target.value) })} style={{ width: 100 }} />
                    </div>
                    <div className="field">
                      <label>Max Single Pos (%)</label>
                      <input type="number" step={1} min={5} max={60} value={cfgDraft.max_single_position_pct} onChange={(e) => setCfgDraft({ ...cfgDraft, max_single_position_pct: Number(e.target.value) })} style={{ width: 100 }} />
                    </div>
                    <div className="field">
                      <label>Max Sector (%)</label>
                      <input type="number" step={1} min={10} max={80} value={cfgDraft.max_sector_exposure_pct} onChange={(e) => setCfgDraft({ ...cfgDraft, max_sector_exposure_pct: Number(e.target.value) })} style={{ width: 100 }} />
                    </div>
                    <div className="field">
                      <label>Mode</label>
                      <select value={cfgDraft.mode} onChange={(e) => setCfgDraft({ ...cfgDraft, mode: e.target.value })}>
                        <option value="paper">paper</option>
                        <option value="semi_auto">semi_auto</option>
                        <option value="signal_only">signal_only</option>
                      </select>
                    </div>
                  </div>
                </form>
              )}

              <div className="panel">
                <div className="panel-header">
                  <div className="panel-title">Order & Indian Statutory Tax Audit Ledger</div>
                  <div className="panel-sub">Includes STT, NSE txn, SEBI fee, Stamp Duty, GST & slippage</div>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Order ID</th>
                        <th>Symbol</th>
                        <th>Side</th>
                        <th className="num">Qty</th>
                        <th className="num">Price</th>
                        <th className="num">Value</th>
                        <th className="num">STT+Tax+Slip</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.orders.map((o) => (
                        <tr key={o.order_id}>
                          <td className="mono secondary">{o.order_id}</td>
                          <td className="mono"><strong>{o.symbol}</strong></td>
                          <td><span className={`badge ${o.side === 'BUY' ? 'buy' : 'sell'}`}>{o.side}</span></td>
                          <td className="num">{o.quantity}</td>
                          <td className="num">₹{o.price.toFixed(2)}</td>
                          <td className="num">{fmtINR(o.estimated_value)}</td>
                          <td className="num warn">{o.cost_breakdown ? `₹${o.cost_breakdown.total_charges.toFixed(2)} (${o.cost_breakdown.total_bps.toFixed(1)}bps)` : '—'}</td>
                          <td>
                            <span className={`badge ${o.status === 'FILLED' ? 'filled' : o.status === 'PENDING_APPROVAL' ? 'pending' : 'rejected'}`}>
                              {o.status}
                            </span>
                          </td>
                          <td>
                            {o.status === 'PENDING_APPROVAL' ? (
                              <div style={{ display: 'flex', gap: 5 }}>
                                <button
                                  className="btn btn-gain btn-sm"
                                  disabled={busyOrderId === o.order_id}
                                  onClick={() => handleApproveOrder(o.order_id)}
                                >
                                  {busyOrderId === o.order_id ? 'Working...' : 'Approve'}
                                </button>
                                <button
                                  className="btn btn-loss btn-sm"
                                  disabled={busyOrderId === o.order_id}
                                  onClick={() => handleCancelOrder(o.order_id)}
                                >
                                  {busyOrderId === o.order_id ? 'Working...' : 'Cancel'}
                                </button>
                              </div>
                            ) : (
                              <span className="muted" style={{ fontSize: 11 }}>{o.rejection_reason || 'Logged'}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {data.storage && (
                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">SQLite Persistence & Signal Journal ({data.storage.engine})</div>
                      <div className="panel-sub">
                        {data.storage.db_file} ({data.storage.size_kb} KB) · {data.storage.counts.holdings} holdings · {data.storage.counts.orders} orders · {data.storage.counts.equity_points} NAV pts · {data.storage.counts.signal_journal} journal rows
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn btn-primary btn-sm" onClick={handleSnapshotSignals}>
                        Snapshot Signals
                      </button>
                      <button className="btn btn-loss btn-sm" onClick={handleResetAccount}>
                        Reset Paper Account
                      </button>
                    </div>
                  </div>
                  {data.signal_journal && data.signal_journal.length > 0 && (
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Logged (IST)</th>
                            <th>Regime</th>
                            <th>Symbol</th>
                            <th>Action</th>
                            <th className="num">Score</th>
                            <th className="num">Entry</th>
                            <th className="num">SL</th>
                            <th className="num">Target</th>
                            <th className="num">R:R</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.signal_journal.slice(0, 10).map((entry) => (
                            <tr key={entry.id}>
                              <td className="mono secondary">{entry.logged_at_ist}</td>
                              <td className="secondary">{entry.regime_label}</td>
                              <td className="mono"><strong>{entry.symbol}</strong></td>
                              <td><span className={`badge ${entry.action.includes('BUY') ? 'buy' : entry.action === 'HOLD' ? 'neutral' : 'sell'}`}>{entry.action}</span></td>
                              <td className="num">{entry.composite_score.toFixed(1)}</td>
                              <td className="num">₹{entry.entry.toFixed(2)}</td>
                              <td className="num loss">₹{entry.stop_loss.toFixed(2)}</td>
                              <td className="num gain">₹{entry.target.toFixed(2)}</td>
                              <td className="num">{entry.risk_reward.toFixed(2)}x</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {data.alert_status && (
                <div className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">
                        <MessageCircle size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--gain)' }} />
                        WhatsApp-First Alerts & Triggers ({data.alert_status.cost} Free Stack)
                      </div>
                      <div className="panel-sub">
                        Mode: <strong>{data.alert_status.whatsapp_mode || '1-Click wa.me Ready'}</strong> ·{' '}
                        {data.alert_status.whatsapp_numbers_masked && data.alert_status.whatsapp_numbers_masked.length > 0
                          ? `Targets: ${data.alert_status.whatsapp_numbers_masked.join(', ')}`
                          : 'Add WHATSAPP_NUMBERS + CALLMEBOT_API_KEY in .env beside QUANT.exe'} ·{' '}
                        A+ Only: {data.alert_status.only_a_plus ? 'ON (Low Noise)' : 'OFF'}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button id="btn-eval-alerts" className="btn btn-primary btn-sm" onClick={handleEvaluateAlerts}>
                        Scan A+ & Exit Triggers
                      </button>
                      <button id="btn-test-alert" className="btn btn-gain btn-sm" onClick={handleSendTestAlert}>
                        Test WhatsApp Alert
                      </button>
                    </div>
                  </div>
                  <div className="checks-row" style={{ marginBottom: 12 }}>
                    {data.alert_status.channels.map((ch) => (
                      <span key={ch.id} className={`badge ${ch.configured ? 'buy' : 'neutral'}`}>
                        {ch.configured ? 'ACTIVE' : 'SETUP'} · {ch.name} ({ch.cost})
                      </span>
                    ))}
                  </div>
                  {data.alert_history && data.alert_history.length > 0 && (
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Time (IST)</th>
                            <th>Level</th>
                            <th>Category</th>
                            <th>Title</th>
                            <th>Channels</th>
                            <th>WhatsApp</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.alert_history.slice(0, 10).map((a) => (
                            <tr key={a.id}>
                              <td className="mono secondary">{a.fired_at_ist}</td>
                              <td><span className={`badge ${a.level === 'CRITICAL' ? 'breach' : a.level === 'WARNING' ? 'warn' : a.level === 'OPPORTUNITY' ? 'buy' : 'neutral'}`}>{a.level}</span></td>
                              <td className="secondary">{a.category}</td>
                              <td>{a.title}</td>
                              <td className="mono secondary">{a.channels}</td>
                              <td>
                                {a.wa_link ? (
                                  <a className="btn btn-gain btn-sm" href={a.wa_link} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'none' }}>
                                    Open WA
                                  </a>
                                ) : (
                                  <span className="muted">—</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              <div className="grid-equal">
                {data.privacy && (
                  <div className="panel">
                    <div className="panel-header">
                      <div className="panel-title">
                        <Lock size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--accent-blue)' }} />
                        Privacy & Security Posture
                      </div>
                      <span className="badge pass">LOCAL-FIRST</span>
                    </div>
                    <div className="table-wrap">
                      <table>
                        <tbody>
                          <tr><td className="secondary">Network Binding</td><td className="mono">{data.privacy.bind_host} (private to your PC)</td></tr>
                          <tr><td className="secondary">Optional PIN Lock</td><td className="mono">{data.privacy.pin_lock_enabled ? 'ENABLED' : 'OFF (set QUANT_ACCESS_PIN in .env)'}</td></tr>
                          <tr><td className="secondary">Secrets & API Keys</td><td className="secondary">{data.privacy.secrets_storage}</td></tr>
                          <tr><td className="secondary">Database Storage</td><td className="secondary">{data.privacy.database_storage}</td></tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {data.global_preview && (
                  <div className="panel">
                    <div className="panel-header">
                      <div className="panel-title">
                        <Globe size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--accent-blue)' }} />
                        Global Markets Expansion (Ready)
                      </div>
                      <span className="badge neutral">PHASE NEXT</span>
                    </div>
                    <div className="checks-row" style={{ marginBottom: 8 }}>
                      <span className="badge buy">ACTIVE: INDIA (NSE / INR ₹)</span>
                      <span className="badge neutral">READY: US / GLOBAL (USD $)</span>
                    </div>
                    <div className="table-wrap">
                      <table>
                        <tbody>
                          {data.global_preview.map((g) => (
                            <tr key={g.symbol}>
                              <td className="mono"><strong>{g.symbol}</strong></td>
                              <td className="secondary">{g.name}</td>
                              <td className="mono muted">{g.market} · {g.currency}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>

              <TradeJournalPanel
                journalStats={data.journal_stats}
                macroEvents={data.macro_events}
              />

              <DhanIntegrationPanel onToast={showToast} />

              <BrokerSafetyPanel
                symbols={data.signals.map((s) => s.symbol)}
                safety={data.broker_safety}
                onToast={showToast}
              />

              <div className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">Pluggable Indian Broker Adapters</div>
                    <div className="panel-sub">Drop credentials into .env when ready to graduate from Paper Mode</div>
                  </div>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Broker</th>
                        <th>Status</th>
                        <th>API Cost</th>
                        <th>Env Vars</th>
                        <th>Notes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.brokers.map((b) => (
                        <tr key={b.id}>
                          <td><strong>{b.name}</strong></td>
                          <td><span className={`badge ${b.status === 'ACTIVE' ? 'buy' : 'neutral'}`}>{b.status}</span></td>
                          <td className="secondary">{b.cost}</td>
                          <td className="mono muted" style={{ fontSize: 11 }}>{b.env_vars}</td>
                          <td className="secondary" style={{ whiteSpace: 'normal', maxWidth: 320 }}>{b.notes}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </main>
      </div>

      <Stock360Modal
        symbol={stock360Symbol}
        onClose={() => setStock360Symbol(null)}
        onOpenChart={(sym) => {
          setChartSymbol(sym);
          setActiveTab('charts');
        }}
        onOpenOptions={(sym) => {
          setOptSymbol(sym);
          setOptSearch(sym);
          setActiveTab('options');
        }}
        onStageTrade={async (sym, qty, segment, sl, target, rationale) => {
          try {
            const r = await fetch('/api/orders', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                symbol: sym,
                side: 'BUY',
                quantity: qty,
                segment,
                rationale,
                stop_loss: sl,
                target,
                execute_immediately: false,
              }),
            });
            if (r.ok) {
              const json = await r.json();
              if (json.dashboard) setData(json.dashboard);
              showToast(`Staged ${sym} (${qty} qty) for 1-click confirmation`);
            } else {
              const err = await r.json().catch(() => ({}));
              showToast(err.detail || `Could not stage ${sym}`);
            }
          } catch {
            showToast(`Network error staging ${sym}`);
          }
        }}
      />

      {toast && (
        <div className="toast">
          <AlertTriangle size={13} style={{ verticalAlign: 'middle', marginRight: 7, color: 'var(--accent-blue)' }} />
          {toast}
        </div>
      )}
    </div>
  );
}

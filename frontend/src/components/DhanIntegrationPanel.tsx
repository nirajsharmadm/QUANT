import React, { useCallback, useEffect, useState } from 'react';
import { KeyRound, Link2, RefreshCw, Search, Wallet } from 'lucide-react';

interface DhanStatus {
  broker: string;
  configured: boolean;
  client_id_masked: string | null;
  base_url: string;
  websocket_url: string;
  scrip_master: {
    cached: boolean;
    cache_file: string;
    indexed_symbols: number;
    age_hours: number | null;
  };
  safety?: {
    dry_run: boolean;
    max_live_order_inr: number;
  };
}

interface DhanFunds {
  available_balance: number;
  sod_limit: number;
  utilized_amount: number;
  collateral_amount: number;
  receivable_amount: number;
}

interface DhanProfile {
  token_validity?: string | null;
  active_segment?: string | null;
  ddpi?: string | null;
  mtf?: string | null;
  data_plan?: string | null;
  data_validity?: string | null;
}

interface DhanSummary {
  ok: boolean;
  status: string;
  error?: string;
  funds?: DhanFunds;
  holdings?: Record<string, unknown>[];
  positions?: Record<string, unknown>[];
  orders?: Record<string, unknown>[];
  trades?: Record<string, unknown>[];
  forever_orders?: Record<string, unknown>[];
  profile?: DhanProfile;
  counts?: {
    holdings: number;
    positions: number;
    orders: number;
    trades: number;
    forever_orders: number;
  };
}

type DhanTab = 'holdings' | 'positions' | 'orders' | 'trades' | 'forever' | 'profile';

interface Props {
  onToast: (msg: string) => void;
}

const fmtINR = (val: unknown) => {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '₹0.00';
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

export default function DhanIntegrationPanel({ onToast }: Props) {
  const [status, setStatus] = useState<DhanStatus | null>(null);
  const [summary, setSummary] = useState<DhanSummary | null>(null);
  const [activeTab, setActiveTab] = useState<DhanTab>('holdings');
  const [syncing, setSyncing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [loadingSummary, setLoadingSummary] = useState(false);
  const [saving, setSaving] = useState(false);
  const [clientIdInput, setClientIdInput] = useState('');
  const [tokenInput, setTokenInput] = useState('');
  const [connMsg, setConnMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [lookupSym, setLookupSym] = useState('RELIANCE');
  const [lookupRes, setLookupRes] = useState<Record<string, unknown> | null>(null);

  const loadSummary = useCallback(async (showFeedback = false) => {
    setLoadingSummary(true);
    try {
      const r = await fetch('/api/dhan/summary');
      const json: DhanSummary = await r.json();
      setSummary(json);
      if (json.ok) {
        setConnMsg({
          ok: true,
          text: `Connected to DhanHQ v2 · Balance: ${fmtINR(json.funds?.available_balance)} · Holdings: ${json.counts?.holdings ?? 0} · Positions: ${json.counts?.positions ?? 0} · Orders: ${json.counts?.orders ?? 0}`,
        });
        if (showFeedback) onToast('Refreshed live DhanHQ v2 account data');
      } else if (showFeedback) {
        onToast(json.error || 'Could not load Dhan account summary');
      }
    } catch {
      if (showFeedback) onToast('Network error loading Dhan summary');
    } finally {
      setLoadingSummary(false);
    }
  }, [onToast]);

  const loadStatus = useCallback(async () => {
    const r = await fetch('/api/dhan/status');
    if (r.ok) {
      const st: DhanStatus = await r.json();
      setStatus(st);
      if (st.configured) {
        loadSummary(false).catch(() => undefined);
      }
    }
  }, [loadSummary]);

  useEffect(() => {
    loadStatus().catch(() => undefined);
  }, [loadStatus]);

  const handleSyncMaster = async () => {
    setSyncing(true);
    try {
      const r = await fetch('/api/dhan/sync-scrip-master?force=true', { method: 'POST' });
      const json = await r.json();
      if (json.ok) {
        onToast(`Dhan scrip master synced: ${json.indexed_symbols} NSE symbols indexed`);
      } else {
        onToast(json.error || 'Could not sync Dhan scrip master');
      }
      await loadStatus();
    } finally {
      setSyncing(false);
    }
  };

  const handleTestConn = async () => {
    setTesting(true);
    try {
      const r = await fetch('/api/dhan/test-connection');
      const json = await r.json();
      if (json.ok) {
        setConnMsg({ ok: true, text: json.message || `Connected! Balance: ${fmtINR(json.available_balance)}` });
        onToast('DhanHQ v2 connection verified!');
        await loadSummary(false);
      } else {
        setConnMsg({ ok: false, text: json.error || json.status || 'Not connected' });
        onToast(json.error || 'DhanHQ connection check failed');
      }
    } finally {
      setTesting(false);
    }
  };

  const handleSaveToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tokenInput.trim()) return;
    setSaving(true);
    try {
      const r = await fetch('/api/dhan/credentials', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          client_id: clientIdInput.trim() || undefined,
          access_token: tokenInput.trim(),
          persist_env: true,
        }),
      });
      const json = await r.json();
      if (r.ok) {
        setTokenInput('');
        setClientIdInput('');
        if (json.status) setStatus(json.status);
        const c = json.connection;
        if (c?.ok) {
          setConnMsg({ ok: true, text: c.message || 'Saved & connected to DhanHQ v2!' });
          onToast('Dhan token saved locally & connected!');
          await loadSummary(false);
        } else {
          setConnMsg({ ok: false, text: c?.error || 'Saved to .env, but connection check failed.' });
          onToast('Saved to .env — check token validity');
        }
      } else {
        onToast(json.detail || 'Could not save Dhan token');
      }
    } finally {
      setSaving(false);
    }
  };

  const handleLookup = async () => {
    const sym = lookupSym.trim().toUpperCase();
    if (!sym) return;
    const r = await fetch(`/api/dhan/lookup/${sym}`);
    if (r.ok) setLookupRes(await r.json());
  };

  const holdings = summary?.holdings ?? [];
  const positions = summary?.positions ?? [];
  const orders = summary?.orders ?? [];
  const trades = summary?.trades ?? [];
  const foreverOrders = summary?.forever_orders ?? [];
  const funds = summary?.funds;
  const profile = summary?.profile;

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Link2 size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--accent-blue)' }} />
            DhanHQ v2 Live Terminal (Free Trading API)
          </div>
          <div className="panel-sub">
            {status?.configured
              ? `Live account active (Client ID: ${status.client_id_masked})`
              : 'Paste your Dhan Client ID & 24h Access Token below — saved locally to .env (no Notepad needed!)'}
            {status?.scrip_master
              ? ` · Scrip Master: ${status.scrip_master.indexed_symbols} NSE symbols`
              : ''}
          </div>
        </div>
        <div className="controls-row">
          <span className={`badge ${summary?.ok ? 'buy' : status?.configured ? 'warn' : 'neutral'}`}>
            {summary?.ok ? 'LIVE CONNECTED' : status?.configured ? 'KEYS LOADED' : 'NEEDS TOKEN'}
          </span>
          <span className={`badge ${status?.safety?.dry_run !== false ? 'warn' : 'breach'}`}>
            {status?.safety?.dry_run !== false ? 'DRY-RUN SAFE' : 'LIVE ARMED'}
          </span>
          <button className="btn btn-sm" onClick={() => loadSummary(true)} disabled={loadingSummary || !status?.configured}>
            <Wallet size={12} /> {loadingSummary ? 'Loading...' : 'Refresh Live Account'}
          </button>
          <button className="btn btn-sm" onClick={handleSyncMaster} disabled={syncing}>
            <RefreshCw size={12} /> {syncing ? 'Syncing CSV...' : 'Sync Scrip Master'}
          </button>
          <button className="btn btn-primary btn-sm" onClick={handleTestConn} disabled={testing}>
            {testing ? 'Checking...' : 'Test Connection'}
          </button>
        </div>
      </div>

      {/* Live Dhan Account KPIs */}
      {summary?.ok && funds && (
        <div className="kpi-grid" style={{ marginBottom: 14 }}>
          <div className="kpi-card">
            <div className="kpi-label">Available Balance</div>
            <div className="kpi-value gain">{fmtINR(funds.available_balance)}</div>
            <div className="kpi-sub mono">SOD Limit: {fmtINR(funds.sod_limit)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Utilized Margin</div>
            <div className="kpi-value warn">{fmtINR(funds.utilized_amount)}</div>
            <div className="kpi-sub mono">Receivable: {fmtINR(funds.receivable_amount)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Collateral Margin</div>
            <div className="kpi-value">{fmtINR(funds.collateral_amount)}</div>
            <div className="kpi-sub mono">Pledged securities</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Demat Holdings</div>
            <div className="kpi-value">{summary.counts?.holdings ?? 0}</div>
            <div className="kpi-sub mono">Live equity/ETF positions</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Orders / Trades</div>
            <div className="kpi-value">{summary.counts?.orders ?? 0} / {summary.counts?.trades ?? 0}</div>
            <div className="kpi-sub mono">Positions: {summary.counts?.positions ?? 0} · GTT: {summary.counts?.forever_orders ?? 0}</div>
          </div>
        </div>
      )}

      {/* Inline Daily Token Updater (Zero Notepad!) */}
      <form className="controls-row" onSubmit={handleSaveToken} style={{ marginBottom: 12 }}>
        <div className="field">
          <label>Dhan Client ID {status?.configured ? '(optional — keep current)' : ''}</label>
          <input
            type="text"
            value={clientIdInput}
            onChange={(e) => setClientIdInput(e.target.value)}
            placeholder={status?.client_id_masked || 'Enter Client ID once'}
            style={{ width: 170 }}
          />
        </div>
        <div className="field" style={{ flex: 1, minWidth: 220 }}>
          <label>Today&apos;s 24h Dhan Access Token (saved locally to .env)</label>
          <input
            type="password"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="Paste token from web.dhan.co → Profile → Access DhanHQ APIs"
            style={{ width: '100%' }}
          />
        </div>
        <button id="btn-save-dhan-token" type="submit" className="btn btn-gain btn-sm" disabled={saving || !tokenInput.trim()}>
          <KeyRound size={12} /> {saving ? 'Connecting...' : 'Save & Connect'}
        </button>
      </form>

      {connMsg && (
        <div className={`cost-box mono ${connMsg.ok ? 'gain' : 'warn'}`} style={{ marginBottom: 12 }}>
          {connMsg.text}
        </div>
      )}

      {/* Live Dhan Terminal Tabs */}
      {summary?.ok && (
        <div style={{ marginBottom: 14 }}>
          <div className="controls-row" style={{ marginBottom: 10 }}>
            {([
              ['holdings', `Holdings (${holdings.length})`],
              ['positions', `Positions (${positions.length})`],
              ['orders', `Order Book (${orders.length})`],
              ['trades', `Trade Book (${trades.length})`],
              ['forever', `GTT / Forever (${foreverOrders.length})`],
              ['profile', 'Profile & APIs'],
            ] as [DhanTab, string][]).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`btn btn-sm ${activeTab === key ? 'btn-primary' : ''}`}
                onClick={() => setActiveTab(key)}
              >
                {label}
              </button>
            ))}
          </div>

          {activeTab === 'holdings' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th className="num">Qty</th>
                    <th className="num">Available</th>
                    <th className="num">Avg Cost</th>
                    <th className="num">LTP</th>
                    <th className="num">P&amp;L</th>
                  </tr>
                </thead>
                <tbody>
                  {holdings.length === 0 ? (
                    <tr><td colSpan={6} className="muted" style={{ textAlign: 'center', padding: 14 }}>No live demat holdings in your Dhan account yet.</td></tr>
                  ) : holdings.map((h, i) => {
                    const qty = Number(h.totalQty ?? 0);
                    const avg = Number(h.avgCostPrice ?? 0);
                    const ltp = Number(h.lastTradedPrice ?? 0);
                    const pnl = (ltp - avg) * qty;
                    return (
                      <tr key={String(h.securityId ?? i)}>
                        <td className="mono">{String(h.tradingSymbol ?? h.securityId ?? '—')}</td>
                        <td className="num">{qty}</td>
                        <td className="num">{Number(h.availableQty ?? 0)}</td>
                        <td className="num">{fmtINR(avg)}</td>
                        <td className="num">{fmtINR(ltp)}</td>
                        <td className={`num ${pnl >= 0 ? 'gain' : 'loss'}`}>{fmtINR(pnl)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'positions' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Product</th>
                    <th className="num">Net Qty</th>
                    <th className="num">Buy Avg</th>
                    <th className="num">Sell Avg</th>
                    <th className="num">Realized P&amp;L</th>
                    <th className="num">Unrealized P&amp;L</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.length === 0 ? (
                    <tr><td colSpan={7} className="muted" style={{ textAlign: 'center', padding: 14 }}>No open live positions on Dhan right now.</td></tr>
                  ) : positions.map((p, i) => {
                    const rp = Number(p.realizedProfit ?? 0);
                    const up = Number(p.unrealizedProfit ?? 0);
                    return (
                      <tr key={String(p.securityId ?? i)}>
                        <td className="mono">{String(p.tradingSymbol ?? '—')}</td>
                        <td><span className="badge neutral">{String(p.productType ?? '—')}</span></td>
                        <td className="num">{Number(p.netQty ?? 0)}</td>
                        <td className="num">{fmtINR(p.buyAvg)}</td>
                        <td className="num">{fmtINR(p.sellAvg)}</td>
                        <td className={`num ${rp >= 0 ? 'gain' : 'loss'}`}>{fmtINR(rp)}</td>
                        <td className={`num ${up >= 0 ? 'gain' : 'loss'}`}>{fmtINR(up)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'orders' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Symbol</th>
                    <th>Side</th>
                    <th className="num">Qty</th>
                    <th>Type</th>
                    <th className="num">Price</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.length === 0 ? (
                    <tr><td colSpan={7} className="muted" style={{ textAlign: 'center', padding: 14 }}>No orders placed on Dhan today.</td></tr>
                  ) : orders.map((o, i) => (
                    <tr key={String(o.orderId ?? i)}>
                      <td className="mono" style={{ fontSize: 11 }}>{String(o.createTime ?? '—')}</td>
                      <td className="mono">{String(o.tradingSymbol ?? '—')}</td>
                      <td><span className={`badge ${String(o.transactionType) === 'BUY' ? 'buy' : 'sell'}`}>{String(o.transactionType ?? '—')}</span></td>
                      <td className="num">{Number(o.quantity ?? 0)}</td>
                      <td>{String(o.orderType ?? '—')}</td>
                      <td className="num">{fmtINR(o.price)}</td>
                      <td><span className="badge neutral">{String(o.orderStatus ?? '—')}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'trades' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Symbol</th>
                    <th>Side</th>
                    <th className="num">Qty</th>
                    <th className="num">Traded Price</th>
                    <th>Exchange Order ID</th>
                  </tr>
                </thead>
                <tbody>
                  {trades.length === 0 ? (
                    <tr><td colSpan={6} className="muted" style={{ textAlign: 'center', padding: 14 }}>No executed trades on Dhan today.</td></tr>
                  ) : trades.map((t, i) => (
                    <tr key={String(t.exchangeTradeId ?? i)}>
                      <td className="mono" style={{ fontSize: 11 }}>{String(t.exchangeTime ?? '—')}</td>
                      <td className="mono">{String(t.tradingSymbol ?? '—')}</td>
                      <td><span className={`badge ${String(t.transactionType) === 'BUY' ? 'buy' : 'sell'}`}>{String(t.transactionType ?? '—')}</span></td>
                      <td className="num">{Number(t.tradedQuantity ?? 0)}</td>
                      <td className="num">{fmtINR(t.tradedPrice)}</td>
                      <td className="mono" style={{ fontSize: 11 }}>{String(t.exchangeOrderId ?? '—')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'forever' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Flag</th>
                    <th>Side</th>
                    <th className="num">Qty</th>
                    <th className="num">Trigger</th>
                    <th className="num">Price</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {foreverOrders.length === 0 ? (
                    <tr><td colSpan={7} className="muted" style={{ textAlign: 'center', padding: 14 }}>No GTT / Forever orders active on Dhan.</td></tr>
                  ) : foreverOrders.map((f, i) => (
                    <tr key={String(f.orderId ?? i)}>
                      <td className="mono">{String(f.tradingSymbol ?? '—')}</td>
                      <td>{String(f.orderFlag ?? '—')}</td>
                      <td><span className={`badge ${String(f.transactionType) === 'BUY' ? 'buy' : 'sell'}`}>{String(f.transactionType ?? '—')}</span></td>
                      <td className="num">{Number(f.quantity ?? 0)}</td>
                      <td className="num">{fmtINR(f.triggerPrice)}</td>
                      <td className="num">{fmtINR(f.price)}</td>
                      <td><span className="badge neutral">{String(f.orderStatus ?? '—')}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'profile' && (
            <div className="cost-box mono" style={{ fontSize: 12, lineHeight: 1.7 }}>
              <div><strong>Active Segments:</strong> {profile?.active_segment || '—'}</div>
              <div><strong>Token Validity:</strong> {profile?.token_validity || '24h rolling token'}</div>
              <div><strong>DDPI:</strong> {profile?.ddpi || '—'} &nbsp;|&nbsp; <strong>MTF:</strong> {profile?.mtf || '—'}</div>
              <div><strong>Dhan Data Plan:</strong> {profile?.data_plan || 'Inactive (free Trading API only)'} {profile?.data_validity ? `(until ${profile.data_validity})` : ''}</div>
              <div className="muted" style={{ marginTop: 6 }}>
                Market Data stays on <strong>yfinance (₹0/month)</strong> automatically so you pay ₹0 in data subscription fees while keeping full DhanHQ v2 execution &amp; account monitoring ready.
              </div>
            </div>
          )}
        </div>
      )}

      <div className="controls-row">
        <div className="field">
          <label>Security ID Lookup</label>
          <input
            type="text"
            value={lookupSym}
            onChange={(e) => setLookupSym(e.target.value.toUpperCase())}
            placeholder="e.g. RELIANCE"
            style={{ width: 140 }}
          />
        </div>
        <button className="btn btn-sm" onClick={handleLookup}>
          <Search size={12} /> Lookup
        </button>
        {lookupRes && (
          <span className="mono secondary" style={{ fontSize: 11.5 }}>
            {lookupRes.found
              ? `${String(lookupRes.symbol)} → securityId: ${String(lookupRes.security_id)} (${String(lookupRes.exchange_segment)})`
              : `${String(lookupRes.symbol)} not found — click Sync Scrip Master first`}
          </span>
        )}
      </div>
    </div>
  );
}

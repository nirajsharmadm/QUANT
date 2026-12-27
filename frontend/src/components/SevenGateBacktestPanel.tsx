import React, { useState } from 'react';
import { Play } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

interface Props {
  symbols: string[];
  onToast: (msg: string) => void;
}

interface Bt7Result {
  symbol: string;
  bars_tested: number;
  start_date: string;
  end_date: string;
  initial_capital_inr: number;
  final_equity_inr: number;
  net_pnl_inr: number;
  total_return_pct: number;
  total_trades: number;
  win_rate_pct: number;
  profit_factor: number;
  expectancy_per_trade_inr: number;
  avg_win_inr: number;
  avg_loss_inr: number;
  max_consecutive_losses: number;
  max_drawdown_pct: number;
  total_fees_inr: number;
  dp_charges_included: boolean;
  edge_status: string;
  monthly_pnl: { month: string; pnl_inr: number }[];
  curve: { date: string; equity_inr: number }[];
  recent_trades: {
    entry_date: string;
    exit_date: string;
    qty: number;
    entry: number;
    exit: number;
    fees_inr: number;
    net_pnl_inr: number;
    return_pct: number;
    reason: string;
  }[];
}

const fmtINR = (v: number) => `₹${v.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;

export default function SevenGateBacktestPanel({ symbols, onToast }: Props) {
  const [symbol, setSymbol] = useState(symbols.includes('BEL') ? 'BEL' : symbols[0] || 'RELIANCE');
  const [period, setPeriod] = useState('3y');
  const [capital, setCapital] = useState(10000);
  const [minGates, setMinGates] = useState(5);
  const [includeDp, setIncludeDp] = useState(true);
  const [loading, setLoading] = useState(false);
  const [res, setRes] = useState<Bt7Result | null>(null);

  const runProof = async () => {
    setLoading(true);
    try {
      const r = await fetch('/api/backtest/7gate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          symbol,
          period,
          initial_capital_inr: capital,
          min_gates: minGates,
          include_dp_charge: includeDp,
          market: 'IN',
        }),
      });
      if (r.ok) {
        const json: Bt7Result = await r.json();
        setRes(json);
        onToast(`7-Gate proof done for ${symbol}: ${json.edge_status} (PF ${json.profit_factor})`);
      } else {
        const err = await r.json();
        onToast(err.detail || '7-Gate backtest failed');
      }
    } finally {
      setLoading(false);
    }
  };

  const edgeBadge = (s: string) =>
    s === 'EDGE_VERIFIED' ? 'buy' : s === 'BORDERLINE' ? 'warn' : s === 'NO_EDGE_FILTERED' ? 'sell' : 'neutral';

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">True 7-Gate Historical Backtester (3–5 Year Out-of-Sample Proof)</div>
          <div className="panel-sub">
            Replays exact Supertrend/MACD/RSI/ADX entries, ATR stop-loss, trailing breakeven/profit-lock, Indian STT & ₹15.93 CNC DP charges
          </div>
        </div>
        <div className="controls-row">
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }}>
            {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={period} onChange={(e) => setPeriod(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }}>
            <option value="1y">1 Year</option>
            <option value="3y">3 Years</option>
            <option value="5y">5 Years</option>
          </select>
          <input type="number" min={1000} step={1000} value={capital} onChange={(e) => setCapital(Number(e.target.value) || 10000)} style={{ width: 92, background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }} />
          <select value={minGates} onChange={(e) => setMinGates(Number(e.target.value))} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }}>
            <option value={4}>≥ 4/6 Gates</option>
            <option value={5}>≥ 5/6 Gates</option>
            <option value={6}>6/6 Strict</option>
          </select>
          <label className="toggle-pill">
            <input type="checkbox" checked={includeDp} onChange={(e) => setIncludeDp(e.target.checked)} />
            DP ₹15.93
          </label>
          <button className="btn btn-primary btn-sm" onClick={runProof} disabled={loading}>
            <Play size={11} /> {loading ? 'Testing...' : 'Verify Edge'}
          </button>
        </div>
      </div>

      {res && (
        <>
          <div className="kpi-grid" style={{ marginBottom: 12 }}>
            <div className="kpi-card">
              <div className="kpi-label">Edge Verdict ({res.start_date} → {res.end_date})</div>
              <div style={{ marginTop: 6 }}>
                <span className={`badge ${edgeBadge(res.edge_status)}`}>{res.edge_status}</span>
              </div>
              <div className="kpi-sub mono">{res.total_trades} trades · {res.bars_tested} bars</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Net P&L (After Fees)</div>
              <div className={`kpi-value ${res.net_pnl_inr >= 0 ? 'gain' : 'loss'}`}>{res.net_pnl_inr >= 0 ? '+' : ''}{fmtINR(res.net_pnl_inr)}</div>
              <div className="kpi-sub mono">{res.total_return_pct >= 0 ? '+' : ''}{res.total_return_pct}% · Fees ₹{res.total_fees_inr.toFixed(0)}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Profit Factor / Win Rate</div>
              <div className="kpi-value">{res.profit_factor.toFixed(2)}</div>
              <div className="kpi-sub mono">{res.win_rate_pct}% win · Max loss streak: {res.max_consecutive_losses}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Expectancy / Trade</div>
              <div className={`kpi-value ${res.expectancy_per_trade_inr >= 0 ? 'gain' : 'loss'}`}>
                {res.expectancy_per_trade_inr >= 0 ? '+' : ''}₹{res.expectancy_per_trade_inr.toFixed(0)}
              </div>
              <div className="kpi-sub mono">Max DD -{res.max_drawdown_pct}%</div>
            </div>
          </div>

          <div style={{ width: '100%', height: 200, marginBottom: 14 }}>
            <ResponsiveContainer>
              <AreaChart data={res.curve}>
                <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                <XAxis dataKey="date" hide />
                <YAxis stroke="#64748b" fontSize={10.5} domain={['auto', 'auto']} tickFormatter={(v) => fmtINR(v)} />
                <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 12 }} formatter={(v: number) => [fmtINR(v), 'Equity']} />
                <Area type="monotone" dataKey="equity_inr" stroke="#10b981" fill="rgba(16,185,129,0.14)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          {res.monthly_pnl.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <div className="panel-sub" style={{ marginBottom: 6 }}>Monthly Net P&L Heatmap</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                {res.monthly_pnl.map((m) => (
                  <div
                    key={m.month}
                    className="mono"
                    style={{
                      padding: '4px 8px',
                      borderRadius: 4,
                      fontSize: 10.5,
                      background: m.pnl_inr >= 0 ? 'rgba(16,185,129,0.18)' : 'rgba(244,63,94,0.18)',
                      color: m.pnl_inr >= 0 ? 'var(--gain)' : 'var(--loss)',
                    }}
                  >
                    {m.month}: {m.pnl_inr >= 0 ? '+' : ''}₹{m.pnl_inr.toFixed(0)}
                  </div>
                ))}
              </div>
            </div>
          )}

          {res.recent_trades.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Entry</th>
                    <th>Exit</th>
                    <th className="num">Qty</th>
                    <th className="num">Buy</th>
                    <th className="num">Sell</th>
                    <th className="num">Fees</th>
                    <th className="num">Net P&L</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {res.recent_trades.slice(0, 8).map((t, idx) => (
                    <tr key={idx}>
                      <td className="mono secondary">{t.entry_date}</td>
                      <td className="mono secondary">{t.exit_date}</td>
                      <td className="num">{t.qty}</td>
                      <td className="num">₹{t.entry.toFixed(2)}</td>
                      <td className="num">₹{t.exit.toFixed(2)}</td>
                      <td className="num warn">₹{t.fees_inr.toFixed(2)}</td>
                      <td className={`num ${t.net_pnl_inr >= 0 ? 'gain' : 'loss'}`}>
                        {t.net_pnl_inr >= 0 ? '+' : ''}₹{t.net_pnl_inr.toFixed(2)} ({t.return_pct}%)
                      </td>
                      <td><span className="badge neutral">{t.reason}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

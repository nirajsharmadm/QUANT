import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, CandlestickChart, CheckCircle2, Layers, ShieldAlert, TrendingUp, X, XCircle } from 'lucide-react';

interface GateItem {
  name: string;
  passed: boolean;
  detail: string;
}

interface EventSensitivity {
  id: string;
  name: string;
  category: string;
  probability_tier: string;
  duration_est: string;
  est_impact_pct: number;
  stance: string;
  playbook: string;
}

export interface Stock360Payload {
  ok: boolean;
  symbol: string;
  name: string;
  sector: string;
  segment: string;
  in_universe: boolean;
  data_source: string;
  dhan?: { security_id: string; exchange_segment: string } | null;
  verdict: string;
  verdict_label: string;
  decision_score: number;
  best_horizon: string;
  price: {
    ltp: number;
    day_chg_pct: number;
    ret_5d_pct: number;
    ret_20d_pct: number;
    high_52w: number;
    low_52w: number;
    range_pos_pct: number;
    dist_from_52w_high_pct: number;
  };
  trade_plan: {
    entry: number;
    stop_loss: number;
    target_1: number;
    target_2: number;
    risk_reward: number;
    suggested_qty: number;
    est_capital_inr: number;
    round_trip_fees_inr: number;
    net_profit_t1_inr: number;
    net_loss_sl_inr: number;
    account_capital_inr: number;
  };
  indicators: {
    ema_21: number;
    ema_50: number;
    ema_200: number;
    rsi_14: number;
    adx_14: number;
    macd_hist: number;
    supertrend_dir: string;
    atr_14: number;
    rvol: number;
    pivot?: number | null;
    support_1?: number | null;
    resistance_1?: number | null;
  };
  gates_passed: number;
  gates_total: number;
  gates: GateItem[];
  fundamentals: {
    pe_ratio?: number | null;
    roe_pct?: number | null;
    market_cap_cr?: number | null;
    earnings_days_away?: number | null;
    earnings_safe: boolean;
    beta: number;
  };
  events: EventSensitivity[];
  pros: string[];
  risks: string[];
}

interface Props {
  symbol: string | null;
  onClose: () => void;
  onOpenChart: (symbol: string) => void;
  onOpenOptions: (symbol: string) => void;
  onStageTrade: (symbol: string, qty: number, segment: string, sl: number, target: number, rationale: string) => void;
}

const fmtINR = (val: number) =>
  `₹${Math.abs(val).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

export default function Stock360Modal({ symbol, onClose, onOpenChart, onOpenOptions, onStageTrade }: Props) {
  const [data, setData] = useState<Stock360Payload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!symbol) return;
    let active = true;
    setLoading(true);
    setError(null);
    setData(null);
    fetch(`/api/stock/${encodeURIComponent(symbol)}/360`)
      .then(async (r) => {
        if (!r.ok) {
          const e = await r.json().catch(() => ({}));
          throw new Error(e.detail || `Could not analyze ${symbol}`);
        }
        return r.json();
      })
      .then((json: Stock360Payload) => {
        if (active) setData(json);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbol]);

  if (!symbol) return null;

  const verdictColor =
    data?.verdict === 'STRONG_BUY'
      ? '#22c55e'
      : data?.verdict === 'BUY'
      ? '#38bdf8'
      : data?.verdict === 'WAIT'
      ? '#f59e0b'
      : '#ef4444';

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 999,
        background: 'rgba(2, 6, 23, 0.82)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'center',
        padding: '28px 18px',
        overflowY: 'auto',
      }}
      onClick={onClose}
    >
      <div
        style={{
          width: '100%',
          maxWidth: 1080,
          background: '#0b1220',
          border: '1px solid #263246',
          borderRadius: 12,
          padding: 20,
          boxShadow: '0 24px 60px rgba(0,0,0,0.6)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, marginBottom: 14 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="mono" style={{ fontSize: 20, fontWeight: 800, color: '#f8fafc' }}>{symbol}</span>
              {data && (
                <>
                  <span className="badge neutral">{data.sector}</span>
                  {data.dhan && <span className="badge buy">Dhan ID: {data.dhan.security_id}</span>}
                  {!data.in_universe && <span className="badge warn">LIVE NSE FETCH</span>}
                </>
              )}
            </div>
            <div style={{ fontSize: 12, color: '#94a3b8', marginTop: 2 }}>
              {data ? `${data.name} · 360° Decision Brief (Technicals + Fee-Aware Sizing + Macro/Event Risks + Fundamentals)` : 'Fetching live NSE data & running 360° decision engine...'}
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose} title="Close">
            <X size={14} /> Close
          </button>
        </div>

        {loading && (
          <div style={{ padding: '40px 0', textAlign: 'center', color: '#94a3b8' }} className="mono">
            Analyzing {symbol}... fetching live NSE OHLCV, indicators, fundamentals &amp; macro event shocks...
          </div>
        )}

        {error && (
          <div className="cost-box warn mono" style={{ padding: 14 }}>
            <AlertTriangle size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            {error}
          </div>
        )}

        {data && (
          <>
            {/* Verdict Banner */}
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 12,
                padding: '14px 16px',
                borderRadius: 10,
                background: 'rgba(15, 23, 42, 0.9)',
                border: `1px solid ${verdictColor}`,
                marginBottom: 14,
              }}
            >
              <div>
                <div style={{ fontSize: 10, letterSpacing: '0.1em', textTransform: 'uppercase', color: '#94a3b8' }}>
                  QUANT 360° Decision Verdict
                </div>
                <div style={{ fontSize: 18, fontWeight: 800, color: verdictColor, marginTop: 2 }}>
                  {data.verdict_label}
                </div>
                <div style={{ fontSize: 11.5, color: '#cbd5e1', marginTop: 2 }}>
                  Score: <strong className="mono">{data.decision_score}/100</strong> · Gates: <strong className="mono">{data.gates_passed}/{data.gates_total}</strong> · Horizon: <strong>{data.best_horizon}</strong>
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
                <div style={{ textAlign: 'right' }} className="mono">
                  <div style={{ fontSize: 22, fontWeight: 800 }}>₹{data.price.ltp.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</div>
                  <div className={data.price.day_chg_pct >= 0 ? 'gain' : 'loss'} style={{ fontSize: 11.5 }}>
                    {data.price.day_chg_pct >= 0 ? '+' : ''}{data.price.day_chg_pct}% today · 5D {data.price.ret_5d_pct >= 0 ? '+' : ''}{data.price.ret_5d_pct}% · 20D {data.price.ret_20d_pct >= 0 ? '+' : ''}{data.price.ret_20d_pct}%
                  </div>
                </div>
              </div>
              <div className="controls-row" style={{ gap: 6 }}>
                {data.in_universe && (
                  <>
                    <button
                      className="btn btn-gain btn-sm"
                      onClick={() => {
                        onStageTrade(
                          data.symbol,
                          data.trade_plan.suggested_qty,
                          data.segment,
                          data.trade_plan.stop_loss,
                          data.trade_plan.target_1,
                          `[Stock 360°] ${data.verdict_label} (${data.gates_passed}/7 gates, R:R ${data.trade_plan.risk_reward}x)`
                        );
                        onClose();
                      }}
                    >
                      <TrendingUp size={12} /> Stage Trade ({data.trade_plan.suggested_qty})
                    </button>
                    <button className="btn btn-sm" onClick={() => { onOpenChart(data.symbol); onClose(); }}>
                      <CandlestickChart size={12} /> Full Chart
                    </button>
                    <button className="btn btn-sm" onClick={() => { onOpenOptions(data.symbol); onClose(); }}>
                      <Layers size={12} /> Option Chain
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* Trade Plan + 52W Range */}
            <div className="grid-2" style={{ marginBottom: 12 }}>
              <div className="panel" style={{ margin: 0 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}>
                  Actionable Trade Plan &amp; Fee-Aware Sizing (Capital: {fmtINR(data.trade_plan.account_capital_inr)})
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, marginBottom: 8 }} className="mono">
                  <div className="kpi-card" style={{ padding: 8 }}>
                    <div className="kpi-label">Entry</div>
                    <div style={{ fontSize: 13.5, fontWeight: 700 }}>₹{data.trade_plan.entry.toFixed(2)}</div>
                  </div>
                  <div className="kpi-card" style={{ padding: 8 }}>
                    <div className="kpi-label">Stop-Loss</div>
                    <div className="loss" style={{ fontSize: 13.5, fontWeight: 700 }}>₹{data.trade_plan.stop_loss.toFixed(2)}</div>
                  </div>
                  <div className="kpi-card" style={{ padding: 8 }}>
                    <div className="kpi-label">Target 1</div>
                    <div className="gain" style={{ fontSize: 13.5, fontWeight: 700 }}>₹{data.trade_plan.target_1.toFixed(2)}</div>
                  </div>
                  <div className="kpi-card" style={{ padding: 8 }}>
                    <div className="kpi-label">Target 2</div>
                    <div className="gain" style={{ fontSize: 13.5, fontWeight: 700 }}>₹{data.trade_plan.target_2.toFixed(2)}</div>
                  </div>
                </div>
                <div style={{ fontSize: 11.5, color: '#cbd5e1', display: 'flex', flexWrap: 'wrap', gap: 12 }} className="mono">
                  <span>Qty: <strong>{data.trade_plan.suggested_qty}</strong> ({fmtINR(data.trade_plan.est_capital_inr)})</span>
                  <span>R:R: <strong>{data.trade_plan.risk_reward}x</strong></span>
                  <span>Fees (incl. DP): <strong className="warn">{fmtINR(data.trade_plan.round_trip_fees_inr)}</strong></span>
                  <span className="gain">Net Win: +{fmtINR(data.trade_plan.net_profit_t1_inr)}</span>
                  <span className="loss">Net Loss: -{fmtINR(data.trade_plan.net_loss_sl_inr)}</span>
                </div>
              </div>

              <div className="panel" style={{ margin: 0 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}>
                  52-Week Range, Key Levels &amp; Fundamentals
                </div>
                <div style={{ marginBottom: 10 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }} className="mono">
                    <span>52W Low ₹{data.price.low_52w.toFixed(0)}</span>
                    <span className="muted">{data.price.range_pos_pct}% of range ({data.price.dist_from_52w_high_pct}% from high)</span>
                    <span>52W High ₹{data.price.high_52w.toFixed(0)}</span>
                  </div>
                  <div style={{ height: 7, background: '#1e293b', borderRadius: 4, marginTop: 4, position: 'relative' }}>
                    <div
                      style={{
                        position: 'absolute',
                        left: `${Math.min(96, Math.max(0, data.price.range_pos_pct))}%`,
                        top: -2,
                        width: 11,
                        height: 11,
                        borderRadius: '50%',
                        background: '#38bdf8',
                        border: '2px solid #0b1220',
                      }}
                    />
                  </div>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, fontSize: 11 }} className="mono">
                  <div><span className="muted">P/E</span><div>{data.fundamentals.pe_ratio ?? '—'}</div></div>
                  <div><span className="muted">ROE</span><div>{data.fundamentals.roe_pct ? `${data.fundamentals.roe_pct}%` : '—'}</div></div>
                  <div><span className="muted">Beta</span><div>{data.fundamentals.beta}</div></div>
                  <div>
                    <span className="muted">Earnings</span>
                    <div className={data.fundamentals.earnings_safe ? 'gain' : 'warn'}>
                      {data.fundamentals.earnings_safe
                        ? (data.fundamentals.earnings_days_away ? `Safe (${data.fundamentals.earnings_days_away}d)` : 'Safe')
                        : `Caution (${data.fundamentals.earnings_days_away}d)`}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* 7-Gate Checklist + Pros/Risks */}
            <div className="grid-2" style={{ marginBottom: 12 }}>
              <div className="panel" style={{ margin: 0 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}>
                  <Activity size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                  7-Gate Technical Checklist ({data.gates_passed}/{data.gates_total} Passed)
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {data.gates.map((g) => (
                    <div
                      key={g.name}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        fontSize: 11.5,
                        padding: '5px 8px',
                        borderRadius: 5,
                        background: g.passed ? 'rgba(34, 197, 94, 0.08)' : 'rgba(239, 68, 68, 0.08)',
                        border: `1px solid ${g.passed ? 'rgba(34, 197, 94, 0.25)' : 'rgba(239, 68, 68, 0.25)'}`,
                      }}
                    >
                      <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
                        {g.passed ? <CheckCircle2 size={13} color="#4ade80" /> : <XCircle size={13} color="#f87171" />}
                        {g.name}
                      </span>
                      <span className="mono muted" style={{ fontSize: 10.5 }}>{g.detail}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="panel" style={{ margin: 0 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}>
                  Why Buy vs Why Be Careful
                </div>
                <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#4ade80', fontWeight: 700, marginBottom: 4 }}>
                  Bullish Reasons ({data.pros.length})
                </div>
                <ul style={{ margin: '0 0 10px 0', paddingLeft: 18, fontSize: 11.5, color: '#cbd5e1', lineHeight: 1.5 }}>
                  {data.pros.map((p, i) => <li key={i}>{p}</li>)}
                </ul>
                <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#f87171', fontWeight: 700, marginBottom: 4 }}>
                  Risks &amp; Cautions ({data.risks.length})
                </div>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 11.5, color: '#cbd5e1', lineHeight: 1.5 }}>
                  {data.risks.length === 0 ? <li>No major technical or earnings flags right now.</li> : data.risks.map((r, i) => <li key={i}>{r}</li>)}
                </ul>
                <div className="mono muted" style={{ marginTop: 10, fontSize: 10.5, borderTop: '1px solid #1e293b', paddingTop: 6 }}>
                  EMA21 ₹{data.indicators.ema_21} · EMA50 ₹{data.indicators.ema_50} · EMA200 ₹{data.indicators.ema_200} · ATR ₹{data.indicators.atr_14} · RVOL {data.indicators.rvol}x
                </div>
              </div>
            </div>

            {/* Situation & Macro/Event Sensitivity */}
            <div className="panel" style={{ margin: 0 }}>
              <div className="panel-title" style={{ marginBottom: 8 }}>
                <ShieldAlert size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Situation &amp; Big Event Sensitivity (Tariffs, War, Politics, Rates)
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Event / Scenario</th>
                      <th>Category</th>
                      <th>Odds</th>
                      <th className="num">Est. Stock Impact</th>
                      <th>Stance</th>
                      <th>Action Guidance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.events.map((ev) => (
                      <tr key={ev.id}>
                        <td style={{ fontWeight: 600, fontSize: 11.5 }}>{ev.name}</td>
                        <td><span className="badge neutral">{ev.category}</span></td>
                        <td className="muted" style={{ fontSize: 11 }}>{ev.probability_tier}</td>
                        <td className={`num mono ${ev.est_impact_pct >= 0 ? 'gain' : ev.est_impact_pct <= -10 ? 'loss' : 'warn'}`}>
                          {ev.est_impact_pct >= 0 ? `+${ev.est_impact_pct}%` : `${ev.est_impact_pct}%`}
                        </td>
                        <td>
                          <span className={`badge ${ev.stance.includes('TAILWIND') ? 'pass' : ev.stance === 'HIGH RISK' ? 'breach' : ev.stance === 'MODERATE RISK' ? 'warn' : 'buy'}`}>
                            {ev.stance}
                          </span>
                        </td>
                        <td style={{ fontSize: 10.8, color: '#cbd5e1' }}>{ev.playbook}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

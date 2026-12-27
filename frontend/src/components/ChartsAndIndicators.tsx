import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import {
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
import CandleChart from './CandleChart';
import type { CostPreviewResponse, DepthResponse, IndicatorResponse, Signal } from '../types';

interface Props {
  symbols: string[];
  signals: Signal[];
  initialSymbol?: string;
  onOrderStaged: (symbol: string, side: 'BUY' | 'SELL', qty: number, stopLoss?: number, target?: number) => Promise<void>;
  onToast: (msg: string) => void;
}

interface MtfResponse {
  symbol: string;
  overall_alignment: string;
  bull_timeframes: number;
  total_timeframes: number;
  timeframes: { timeframe: string; available: boolean; trend_bias: string; verdict: string; rsi_14: number; supertrend_dir: string }[];
}

interface FundResponse {
  symbol: string;
  available: boolean;
  pe_ratio: number | null;
  pb_ratio: number | null;
  roe_pct: number | null;
  debt_to_equity: number | null;
  dividend_yield_pct: number | null;
  market_cap_cr: number | null;
  next_earnings_date: string | null;
  earnings_days_away: number | null;
  earnings_safe: boolean;
  note?: string;
}

const fmtINR = (v: number): string =>
  `₹${v.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function ChartsAndIndicators({
  symbols,
  signals,
  initialSymbol = 'RELIANCE',
  onOrderStaged,
}: Props) {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [only10k, setOnly10k] = useState(false);
  const [tail, setTail] = useState(120);
  const [feeMarket, setFeeMarket] = useState<'IN' | 'US'>('IN');
  const [ind, setInd] = useState<IndicatorResponse | null>(null);
  const [depth, setDepth] = useState<DepthResponse | null>(null);
  const [mtf, setMtf] = useState<MtfResponse | null>(null);
  const [fund, setFund] = useState<FundResponse | null>(null);
  const [costs, setCosts] = useState<CostPreviewResponse | null>(null);
  const [orderSide, setOrderSide] = useState<'BUY' | 'SELL'>('BUY');
  const [orderQty, setOrderQty] = useState(1);
  const [overlays, setOverlays] = useState({
    ema9: true,
    ema21: true,
    ema50: false,
    supertrend: true,
    bb: false,
    vwap: false,
  });

  const activeSignal = signals.find((s) => s.symbol === symbol);
  const filteredSymbols = only10k
    ? symbols.filter((s) => {
        const sig = signals.find((x) => x.symbol === s);
        return sig ? sig.affordable_10k !== false : true;
      })
    : symbols;

  const loadAll = useCallback(async () => {
    const [ir, dr, mr, fr] = await Promise.all([
      fetch(`/api/indicators/${symbol}?tail=${tail}`),
      fetch(`/api/depth/${symbol}`),
      fetch(`/api/mtf/${symbol}`),
      fetch(`/api/fundamentals/${symbol}`),
    ]);
    if (ir.ok) setInd(await ir.json());
    if (dr.ok) setDepth(await dr.json());
    if (mr.ok) setMtf(await mr.json());
    if (fr.ok) setFund(await fr.json());
  }, [symbol, tail]);

  useEffect(() => {
    loadAll().catch(() => undefined);
  }, [loadAll]);

  useEffect(() => {
    fetch(`/api/costs/preview?symbol=${symbol}&side=${orderSide}&quantity=${Math.max(1, orderQty)}&market=${feeMarket}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((json) => json && setCosts(json))
      .catch(() => undefined);
  }, [symbol, orderSide, orderQty, feeMarket]);

  const verdictClass = (v: string) =>
    v.includes('BUY') || v.includes('BULL') ? 'buy' : v.includes('SELL') || v.includes('BEAR') ? 'sell' : 'neutral';

  const latest = ind?.latest;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Candlestick Charts, MTF, Fundamentals & Order Book</h1>
          <p className="page-sub">
            TradingView-grade OHLC candlesticks, 25+ indicators, Multi-Timeframe Confluence (15m/1D/1W), Gate 8 Earnings check, DP-accurate fee preview
          </p>
        </div>
        <div className="controls-row">
          <div className="field">
            <label>Symbol</label>
            <select value={symbol} onChange={(e) => setSymbol(e.target.value)}>
              {filteredSymbols.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Bars</label>
            <select value={tail} onChange={(e) => setTail(Number(e.target.value))}>
              <option value={60}>60 Bars</option>
              <option value={120}>120 Bars</option>
              <option value={220}>220 Bars</option>
            </select>
          </div>
          <label className="toggle-pill">
            <input type="checkbox" checked={only10k} onChange={(e) => setOnly10k(e.target.checked)} />
            ₹10K Friendly
          </label>
          <button className="btn btn-sm" onClick={() => loadAll()}>
            <RefreshCw size={12} /> Refresh
          </button>
        </div>
      </div>

      {ind && latest && (
        <>
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">{ind.symbol} LTP & Verdict</div>
              <div className="kpi-value">{fmtINR(ind.ltp)}</div>
              <div className="kpi-sub">
                <span className={`badge ${verdictClass(ind.verdict)}`}>{ind.verdict.replace('_', ' ')}</span>
                <span className="muted mono" style={{ marginLeft: 8, fontSize: 11 }}>
                  B:{ind.summary.total_buy} N:{ind.summary.total_neutral} S:{ind.summary.total_sell}
                </span>
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">MTF Confluence (15m/1D/1W)</div>
              <div className="kpi-value" style={{ fontSize: 15 }}>
                {mtf ? <span className={`badge ${verdictClass(mtf.overall_alignment)}`}>{mtf.overall_alignment}</span> : '—'}
              </div>
              <div className="kpi-sub mono">
                {mtf ? mtf.timeframes.map((tf) => `${tf.timeframe}:${tf.trend_bias[0]}`).join(' · ') : 'Loading...'}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Supertrend / ADX</div>
              <div className={`kpi-value ${latest.supertrend_dir === 'BULL' ? 'gain' : 'loss'}`}>
                {String(latest.supertrend_dir)}
              </div>
              <div className="kpi-sub mono">ST ₹{Number(latest.supertrend).toFixed(1)} · ADX {String(latest.adx_14)}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Gate 8 · Earnings Safety</div>
              <div className="kpi-value" style={{ fontSize: 15 }}>
                <span className={`badge ${fund?.earnings_safe !== false ? 'buy' : 'breach'}`}>
                  {fund?.earnings_safe !== false ? 'CLEAR' : 'EARNINGS SOON'}
                </span>
              </div>
              <div className="kpi-sub mono">
                {fund?.next_earnings_date ? `${fund.next_earnings_date} (${fund.earnings_days_away}d)` : 'No imminent report'}
              </div>
            </div>
            {activeSignal && (
              <div className="kpi-card">
                <div className="kpi-label">7-Gate Conviction</div>
                <div className="kpi-value" style={{ fontSize: 15 }}>
                  <span className={`badge ${activeSignal.conviction_tier === 'A+_TRIGGER' ? 'buy' : activeSignal.conviction_tier === 'A_WATCH' ? 'warn' : 'neutral'}`}>
                    {activeSignal.conviction_tier || 'B_HOLD'}
                  </span>
                </div>
                <div className="kpi-sub mono">
                  {activeSignal.gates_passed ?? 0}/{activeSignal.gates_total ?? 7} Gates · Win {activeSignal.win_prob_pct ?? 50}%
                </div>
              </div>
            )}
          </div>

          <div className="grid-2">
            <div className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">{ind.symbol} Live OHLC Candlesticks & Volume</div>
                  <div className="panel-sub">Zoom, pan & toggle EMA, Supertrend, Bollinger Bands & VWAP</div>
                </div>
                <div className="overlay-bar">
                  {(
                    [
                      ['ema9', 'EMA 9'],
                      ['ema21', 'EMA 21'],
                      ['ema50', 'EMA 50'],
                      ['supertrend', 'Supertrend'],
                      ['bb', 'Bollinger'],
                      ['vwap', 'VWAP'],
                    ] as const
                  ).map(([key, label]) => (
                    <label key={key} className={`overlay-chip ${overlays[key] ? 'on' : ''}`}>
                      <input
                        type="checkbox"
                        checked={overlays[key]}
                        onChange={() => setOverlays((p) => ({ ...p, [key]: !p[key] }))}
                      />
                      {label}
                    </label>
                  ))}
                </div>
              </div>
              <CandleChart data={ind.series} overlays={overlays} height={330} />
              {ind.patterns.length > 0 && (
                <div className="checks-row" style={{ marginTop: 10 }}>
                  {ind.patterns.map((p) => (
                    <span key={p.name} className={`badge ${p.bias === 'BULLISH' ? 'buy' : p.bias === 'BEARISH' ? 'sell' : 'neutral'}`} title={p.meaning}>
                      Candle: {p.name} ({p.bias})
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="panel">
                <div className="panel-header">
                  <div className="panel-title">Smart Order Ticket (DP-Accurate)</div>
                  <div style={{ display: 'flex', gap: 4 }}>
                    <button className={`btn btn-sm ${feeMarket === 'IN' ? 'btn-primary' : ''}`} onClick={() => setFeeMarket('IN')}>IN ₹</button>
                    <button className={`btn btn-sm ${feeMarket === 'US' ? 'btn-primary' : ''}`} onClick={() => setFeeMarket('US')}>US $</button>
                  </div>
                </div>
                <div className="controls-row">
                  <div className="field">
                    <label>Side</label>
                    <select value={orderSide} onChange={(e) => setOrderSide(e.target.value as 'BUY' | 'SELL')}>
                      <option value="BUY">BUY</option>
                      <option value="SELL">SELL</option>
                    </select>
                  </div>
                  <div className="field">
                    <label>Qty</label>
                    <input type="number" min={1} value={orderQty} onChange={(e) => setOrderQty(Math.max(1, Number(e.target.value) || 1))} style={{ width: 82 }} />
                  </div>
                  <button
                    className={`btn btn-sm ${orderSide === 'BUY' ? 'btn-gain' : 'btn-loss'}`}
                    onClick={() => onOrderStaged(symbol, orderSide, orderQty, activeSignal?.stop_loss, activeSignal?.target)}
                  >
                    <ShieldCheck size={13} /> Stage {orderSide}
                  </button>
                </div>
                {costs && (
                  <div className="cost-box mono">
                    <div>Est. Value: <strong>{feeMarket === 'IN' ? fmtINR(costs.side_cost.turnover) : `$${costs.side_cost.turnover.toFixed(2)}`}</strong></div>
                    <div>Side Fees: <span className="warn">{feeMarket === 'IN' ? '₹' : '$'}{costs.side_cost.total_charges.toFixed(2)}</span> (STT {costs.side_cost.stt.toFixed(2)} · DP {costs.side_cost.dp_charges?.toFixed(2) ?? '0.00'})</div>
                    <div>Round-Trip (incl. DP): <span className="warn">{feeMarket === 'IN' ? '₹' : '$'}{costs.round_trip_total_inr.toFixed(2)}</span> (Breakeven: <strong>+{costs.breakeven_move_pct}%</strong>)</div>
                  </div>
                )}
              </div>

              {fund && (
                <div className="panel">
                  <div className="panel-header">
                    <div className="panel-title">Fundamentals & Valuation</div>
                    <span className="badge neutral">{fund.available ? 'LIVE YF' : 'ETF / N/A'}</span>
                  </div>
                  {fund.available ? (
                    <div className="depth-grid mono" style={{ fontSize: 11.5 }}>
                      <div>P/E: <strong>{fund.pe_ratio ?? '—'}</strong></div>
                      <div>P/B: <strong>{fund.pb_ratio ?? '—'}</strong></div>
                      <div>ROE: <strong className="gain">{fund.roe_pct != null ? `${fund.roe_pct}%` : '—'}</strong></div>
                      <div>D/E: <strong>{fund.debt_to_equity ?? '—'}</strong></div>
                      <div>Div Yield: <strong>{fund.dividend_yield_pct != null ? `${fund.dividend_yield_pct}%` : '—'}</strong></div>
                      <div>MCap: <strong>{fund.market_cap_cr ? `₹${(fund.market_cap_cr / 1000).toFixed(1)}K Cr` : '—'}</strong></div>
                    </div>
                  ) : (
                    <div className="muted" style={{ fontSize: 11 }}>{fund.note}</div>
                  )}
                </div>
              )}

              {depth && (
                <div className="panel">
                  <div className="panel-header">
                    <div className="panel-title">5-Level Market Depth (Indicative)</div>
                    <span className={`badge ${depth.pressure === 'BUYERS' ? 'buy' : depth.pressure === 'SELLERS' ? 'sell' : 'neutral'}`}>
                      {depth.pressure} ({depth.imbalance_pct > 0 ? '+' : ''}{depth.imbalance_pct}%)
                    </span>
                  </div>
                  <div className="depth-grid mono">
                    <div>
                      <div className="depth-head gain">BID QTY · PRICE</div>
                      {depth.bids.map((b) => (
                        <div key={`b-${b.level}`} className="depth-row"><span className="gain">{b.qty}</span><span>₹{b.price.toFixed(2)}</span></div>
                      ))}
                    </div>
                    <div>
                      <div className="depth-head loss">PRICE · ASK QTY</div>
                      {depth.asks.map((a) => (
                        <div key={`a-${a.level}`} className="depth-row"><span>₹{a.price.toFixed(2)}</span><span className="loss">{a.qty}</span></div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="grid-equal">
            <div className="panel">
              <div className="panel-header">
                <div className="panel-title">RSI (14) Momentum Oscillator</div>
                <span className="mono secondary">Current: {String(latest.rsi_14)}</span>
              </div>
              <div style={{ width: '100%', height: 165 }}>
                <ResponsiveContainer>
                  <LineChart data={ind.series}>
                    <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                    <XAxis dataKey="date" hide />
                    <YAxis domain={[0, 100]} stroke="#64748b" fontSize={10} />
                    <ReferenceLine y={70} stroke="#f43f5e" strokeDasharray="3 3" />
                    <ReferenceLine y={30} stroke="#10b981" strokeDasharray="3 3" />
                    <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 11.5 }} />
                    <Line type="monotone" dataKey="rsi" stroke="#38bdf8" strokeWidth={1.8} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel">
              <div className="panel-header">
                <div className="panel-title">MACD (12, 26, 9) Histogram</div>
                <span className="mono secondary">Hist: {Number(latest.macd_hist).toFixed(2)}</span>
              </div>
              <div style={{ width: '100%', height: 165 }}>
                <ResponsiveContainer>
                  <BarChart data={ind.series}>
                    <CartesianGrid stroke="#1f2937" strokeDasharray="3 3" />
                    <XAxis dataKey="date" hide />
                    <YAxis stroke="#64748b" fontSize={10} />
                    <ReferenceLine y={0} stroke="#64748b" />
                    <Tooltip contentStyle={{ background: '#11161f', border: '1px solid #2c384b', fontSize: 11.5 }} />
                    <Bar dataKey="macd_hist" name="Histogram">
                      {ind.series.map((pt, i) => (
                        <Cell key={i} fill={pt.macd_hist >= 0 ? '#10b981' : '#f43f5e'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="grid-equal">
            <div className="panel">
              <div className="panel-header">
                <div className="panel-title">All Technical Readings</div>
                <span className="panel-sub">Trend · Momentum · Volatility · Volume</span>
              </div>
              <div className="table-wrap">
                <table>
                  <tbody>
                    <tr><td className="secondary">EMA 9 / 21 / 50 / 200</td><td className="num">{String(latest.ema9)} / {String(latest.ema21)} / {String(latest.ema50)} / {String(latest.ema200)}</td></tr>
                    <tr><td className="secondary">ADX (14) / +DI / -DI</td><td className="num">{String(latest.adx_14)} / {String(latest.plus_di)} / {String(latest.minus_di)}</td></tr>
                    <tr><td className="secondary">Ichimoku / Squeeze</td><td className="num">{String(latest.ichimoku_bias)} / {latest.squeeze_on ? 'ON' : 'OFF'}</td></tr>
                    <tr><td className="secondary">Stochastic %K / %D</td><td className="num">{String(latest.stoch_k)} / {String(latest.stoch_d)}</td></tr>
                    <tr><td className="secondary">CCI (20) / Williams %R</td><td className="num">{String(latest.cci_20)} / {String(latest.williams_r)}</td></tr>
                    <tr><td className="secondary">MFI (14) / ROC (10)</td><td className="num">{String(latest.mfi_14)} / {String(latest.roc_10)}%</td></tr>
                    <tr><td className="secondary">ATR (14) / ATR %</td><td className="num">₹{String(latest.atr_14)} ({String(latest.atr_pct)}%)</td></tr>
                    <tr><td className="secondary">VWAP (20) / RVOL</td><td className="num">₹{String(latest.vwap_20)} / {String(latest.rvol)}x</td></tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div className="panel">
              <div className="panel-header">
                <div className="panel-title">Pivot Points & Key Levels</div>
                <span className="panel-sub">52W High: ₹{ind.support_resistance.high_52w} ({ind.support_resistance.dist_from_52w_high_pct}%)</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Level</th><th className="num">Standard</th><th className="num">Camarilla</th></tr></thead>
                  <tbody>
                    <tr><td className="loss">R3 / R4</td><td className="num">₹{ind.pivots.standard.r3}</td><td className="num">₹{ind.pivots.camarilla.r4}</td></tr>
                    <tr><td className="loss">R2 / R3</td><td className="num">₹{ind.pivots.standard.r2}</td><td className="num">₹{ind.pivots.camarilla.r3}</td></tr>
                    <tr><td className="warn">R1</td><td className="num">₹{ind.pivots.standard.r1}</td><td className="num">—</td></tr>
                    <tr><td><strong>Pivot (PP)</strong></td><td className="num"><strong>₹{ind.pivots.standard.pp}</strong></td><td className="num">—</td></tr>
                    <tr><td className="gain">S1</td><td className="num">₹{ind.pivots.standard.s1}</td><td className="num">—</td></tr>
                    <tr><td className="gain">S2 / S3</td><td className="num">₹{ind.pivots.standard.s2}</td><td className="num">₹{ind.pivots.camarilla.s3}</td></tr>
                    <tr><td className="gain">S3 / S4</td><td className="num">₹{ind.pivots.standard.s3}</td><td className="num">₹{ind.pivots.camarilla.s4}</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}

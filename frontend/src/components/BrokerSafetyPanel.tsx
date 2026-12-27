import React, { useState } from 'react';
import { ShieldCheck } from 'lucide-react';

interface Props {
  symbols: string[];
  safety?: { dry_run: boolean; max_live_order_inr: number; idempotency_enabled: boolean };
  onToast: (msg: string) => void;
}

export default function BrokerSafetyPanel({ symbols, safety, onToast }: Props) {
  const [brokerId, setBrokerId] = useState('dhan');
  const [symbol, setSymbol] = useState(symbols.includes('TATASTEEL') ? 'TATASTEEL' : symbols[0] || 'RELIANCE');
  const [qty, setQty] = useState(10);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);

  const runDryRun = async () => {
    const r = await fetch('/api/brokers/dry-run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ broker_id: brokerId, symbol, side: 'BUY', quantity: qty }),
    });
    if (r.ok) {
      const json = await r.json();
      setResult(json);
      onToast(json.safety_message);
    }
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <ShieldCheck size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--gain)' }} />
            Live Broker Safety Guard & Dry-Run Payload Inspector
          </div>
          <div className="panel-sub">
            LIVE_DRY_RUN: <strong>{safety?.dry_run !== false ? 'TRUE (SAFE)' : 'FALSE'}</strong> ·
            Max Single Live Order Cap: <strong>₹{(safety?.max_live_order_inr ?? 10000).toLocaleString('en-IN')}</strong> ·
            Idempotency Keys: <strong>ON</strong>
          </div>
        </div>
        <div className="controls-row">
          <select value={brokerId} onChange={(e) => setBrokerId(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }}>
            <option value="dhan">DhanHQ (Free)</option>
            <option value="angel">Angel One (Free)</option>
            <option value="upstox">Upstox (Free)</option>
            <option value="fyers">Fyers (Free)</option>
            <option value="kite">Kite (Paid)</option>
          </select>
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} style={{ background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }}>
            {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <input type="number" min={1} value={qty} onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))} style={{ width: 70, background: 'var(--bg-canvas)', color: 'var(--text-primary)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '5px 8px', fontSize: 12 }} />
          <button className="btn btn-primary btn-sm" onClick={runDryRun}>Test Dry-Run</button>
        </div>
      </div>

      {result && (
        <div className="cost-box mono" style={{ whiteSpace: 'pre-wrap', fontSize: 11 }}>
          <div><strong>{String(result.safety_message)}</strong></div>
          <div>Idempotency Key: {String(result.idempotency_key)} · Within ₹{String(result.max_live_order_inr)} Cap: {String(result.within_max_order_cap)}</div>
          <div style={{ marginTop: 6, color: 'var(--text-muted)' }}>
            {JSON.stringify(result.payload, null, 2)}
          </div>
        </div>
      )}
    </div>
  );
}

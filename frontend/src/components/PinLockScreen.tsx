import React, { useState } from 'react';
import { Lock } from 'lucide-react';

interface Props {
  onUnlocked: (token: string) => void;
}

export default function PinLockScreen({ onUnlocked }: Props) {
  const [pin, setPin] = useState('');
  const [error, setError] = useState('');
  const [checking, setChecking] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setChecking(true);
    setError('');
    try {
      const res = await fetch('/api/privacy/verify-pin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pin }),
      });
      const json = await res.json();
      if (res.ok && json.valid && json.token) {
        sessionStorage.setItem('quant_token', json.token);
        onUnlocked(json.token);
      } else {
        setError('Incorrect PIN. Check QUANT_ACCESS_PIN in your local .env file.');
      }
    } catch {
      setError('Backend unreachable. Please ensure QUANT is running.');
    } finally {
      setChecking(false);
    }
  };

  return (
    <div style={{ display: 'grid', placeItems: 'center', minHeight: '100vh', background: 'var(--bg-canvas)' }}>
      <form
        onSubmit={handleSubmit}
        className="panel"
        style={{ width: 340, maxWidth: '92vw', padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div className="brand-mark"><Lock size={14} /></div>
          <div>
            <div className="brand-title">QUANT · LOCKED</div>
            <div className="brand-sub">Private Local Terminal</div>
          </div>
        </div>
        <div className="field">
          <label>Access PIN</label>
          <input
            type="password"
            value={pin}
            autoFocus
            placeholder="Enter QUANT_ACCESS_PIN"
            onChange={(e) => setPin(e.target.value)}
          />
        </div>
        {error && <div className="loss" style={{ fontSize: 11.5 }}>{error}</div>}
        <button type="submit" className="btn btn-primary" disabled={checking || !pin.trim()} style={{ justifyContent: 'center' }}>
          {checking ? 'Verifying...' : 'Unlock Terminal'}
        </button>
      </form>
    </div>
  );
}

import React, { useCallback, useEffect, useState } from 'react';
import { KeyRound, Link2, RefreshCw, Search } from 'lucide-react';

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

interface Props {
  onToast: (msg: string) => void;
}

export default function DhanIntegrationPanel({ onToast }: Props) {
  const [status, setStatus] = useState<DhanStatus | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [clientIdInput, setClientIdInput] = useState('');
  const [tokenInput, setTokenInput] = useState('');
  const [connMsg, setConnMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [lookupSym, setLookupSym] = useState('RELIANCE');
  const [lookupRes, setLookupRes] = useState<Record<string, unknown> | null>(null);

  const loadStatus = useCallback(async () => {
    const r = await fetch('/api/dhan/status');
    if (r.ok) setStatus(await r.json());
  }, []);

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
        setConnMsg({ ok: true, text: json.message || `Connected! Balance: ₹${json.available_balance}` });
        onToast('DhanHQ v2 connection verified!');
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

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Link2 size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--accent-blue)' }} />
            DhanHQ v2 Integration (Free Trading API)
          </div>
          <div className="panel-sub">
            {status?.configured
              ? `Credentials active (Client ID: ${status.client_id_masked})`
              : 'Paste your Dhan Client ID & 24h Access Token below — saved locally to .env (no Notepad needed!)'}
            {status?.scrip_master
              ? ` · Scrip Master: ${status.scrip_master.indexed_symbols} NSE symbols`
              : ''}
          </div>
        </div>
        <div className="controls-row">
          <span className={`badge ${status?.configured ? 'buy' : 'neutral'}`}>
            {status?.configured ? 'KEYS LOADED' : 'NEEDS TOKEN'}
          </span>
          <span className={`badge ${status?.safety?.dry_run !== false ? 'warn' : 'breach'}`}>
            {status?.safety?.dry_run !== false ? 'DRY-RUN SAFE' : 'LIVE ARMED'}
          </span>
          <button className="btn btn-sm" onClick={handleSyncMaster} disabled={syncing}>
            <RefreshCw size={12} /> {syncing ? 'Syncing CSV...' : 'Sync Scrip Master'}
          </button>
          <button className="btn btn-primary btn-sm" onClick={handleTestConn} disabled={testing}>
            {testing ? 'Checking...' : 'Test Connection'}
          </button>
        </div>
      </div>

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
        <div className={`cost-box mono ${connMsg.ok ? 'gain' : 'warn'}`} style={{ marginBottom: 10 }}>
          {connMsg.text}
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

import React, { useCallback, useEffect, useState } from 'react';
import { Link2, RefreshCw, Search } from 'lucide-react';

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
              ? `Credentials detected (Client ID: ${status.client_id_masked})`
              : 'Add DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in .env right next to QUANT.exe'}
            {status?.scrip_master
              ? ` · Scrip Master: ${status.scrip_master.indexed_symbols} NSE symbols`
              : ''}
          </div>
        </div>
        <div className="controls-row">
          <span className={`badge ${status?.configured ? 'buy' : 'neutral'}`}>
            {status?.configured ? 'KEYS LOADED' : 'NEEDS .ENV'}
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

      {connMsg && (
        <div className={`cost-box mono ${connMsg.ok ? 'gain' : 'warn'}`} style={{ marginBottom: 10 }}>
          {connMsg.text}
        </div>
      )}

      <div className="controls-row" style={{ marginBottom: 10 }}>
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

      <div className="cost-box" style={{ fontSize: 11.5 }}>
        <strong>3-Step Dhan Setup (keep tokens strictly local, never commit to GitHub):</strong>
        <br />
        1. Log in to <strong>web.dhan.co</strong> → <strong>Profile</strong> → <strong>Access DhanHQ APIs</strong> → generate a 24h <strong>Access Token</strong> and note your <strong>Client ID</strong>.
        <br />
        2. Create/edit <code>.env</code> right next to <code>QUANT.exe</code>: <code>DHAN_CLIENT_ID=...</code>, <code>DHAN_ACCESS_TOKEN=...</code>, keep <code>LIVE_DRY_RUN=true</code> &amp; <code>MAX_LIVE_ORDER_INR=10000</code>.
        <br />
        3. Restart <code>QUANT.exe</code> → click <strong>Sync Scrip Master</strong> → click <strong>Test Connection</strong>.
      </div>
    </div>
  );
}

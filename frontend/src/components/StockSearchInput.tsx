import React, { useEffect, useRef, useState } from 'react';
import { Search } from 'lucide-react';

export interface SearchHit {
  symbol: string;
  name: string;
  sector?: string;
  exchange_segment?: string;
  security_id?: string;
  in_universe?: boolean;
  source?: string;
}

interface Props {
  id?: string;
  placeholder?: string;
  buttonLabel?: string;
  onSelect: (symbol: string) => void;
  width?: number | string;
}

export default function StockSearchInput({
  id = 'global-stock-search',
  placeholder = 'Search any NSE stock or company name...',
  buttonLabel = '360°',
  onSelect,
  width = '100%',
}: Props) {
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, []);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      setLoading(true);
      fetch(`/api/stocks/search?q=${encodeURIComponent(query.trim())}&limit=12`)
        .then((r) => (r.ok ? r.json() : { results: [] }))
        .then((json) => {
          setHits(json.results || []);
          setActiveIdx(-1);
        })
        .catch(() => setHits([]))
        .finally(() => setLoading(false));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [query, open]);

  const choose = (sym: string) => {
    const clean = sym.trim().toUpperCase();
    if (!clean) return;
    setQuery(clean);
    setOpen(false);
    onSelect(clean);
  };

  return (
    <div ref={wrapRef} style={{ position: 'relative', flex: '0 1 320px', minWidth: 210, width }}>
      <form
        style={{ display: 'flex', alignItems: 'center', gap: 6 }}
        onSubmit={(e) => {
          e.preventDefault();
          if (activeIdx >= 0 && hits[activeIdx]) {
            choose(hits[activeIdx].symbol);
          } else if (query.trim()) {
            choose(query);
          }
        }}
      >
        <div style={{ position: 'relative', flex: 1 }}>
          <Search
            size={12}
            style={{ position: 'absolute', left: 9, top: '50%', transform: 'translateY(-50%)', color: '#64748b' }}
          />
          <input
            id={id}
            type="text"
            autoComplete="off"
            value={query}
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setOpen(true);
            }}
            onKeyDown={(e) => {
              if (!open || hits.length === 0) return;
              if (e.key === 'ArrowDown') {
                e.preventDefault();
                setActiveIdx((i) => (i + 1) % hits.length);
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActiveIdx((i) => (i <= 0 ? hits.length - 1 : i - 1));
              } else if (e.key === 'Escape') {
                setOpen(false);
              }
            }}
            placeholder={placeholder}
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
        </div>
        <button type="submit" className="btn btn-primary btn-sm" title="Open Stock 360° Decision Brief">
          {buttonLabel}
        </button>
      </form>

      {open && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 5px)',
            left: 0,
            right: 0,
            zIndex: 900,
            background: '#0f172a',
            border: '1px solid #334155',
            borderRadius: 8,
            boxShadow: '0 16px 40px rgba(0,0,0,0.65)',
            maxHeight: 340,
            overflowY: 'auto',
          }}
        >
          <div style={{ padding: '5px 10px', fontSize: 10, color: '#64748b', borderBottom: '1px solid #1e293b', display: 'flex', justifyContent: 'space-between' }}>
            <span>{query.trim() ? `Matches across 10,000+ NSE stocks` : 'Popular NSE Stocks'}</span>
            <span>{loading ? 'Searching...' : `${hits.length} results`}</span>
          </div>
          {hits.length === 0 && !loading ? (
            <div style={{ padding: '12px 10px', fontSize: 11.5, color: '#94a3b8' }}>
              No close match for <strong>{query}</strong>. Press Enter to try live Yahoo NSE lookup.
            </div>
          ) : (
            hits.map((h, i) => (
              <div
                key={`${h.symbol}-${h.source}-${i}`}
                onMouseDown={() => choose(h.symbol)}
                onMouseEnter={() => setActiveIdx(i)}
                style={{
                  padding: '7px 10px',
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 8,
                  background: i === activeIdx ? 'rgba(56, 189, 248, 0.14)' : 'transparent',
                  borderBottom: '1px solid rgba(30, 41, 59, 0.6)',
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <strong className="mono" style={{ fontSize: 12, color: '#f8fafc' }}>{h.symbol}</strong>
                    {h.in_universe && <span className="badge buy" style={{ fontSize: 8.5, padding: '1px 5px' }}>CORE</span>}
                    {h.security_id && <span className="mono muted" style={{ fontSize: 9.5 }}>ID {h.security_id}</span>}
                  </div>
                  <div style={{ fontSize: 10.5, color: '#94a3b8', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 230 }}>
                    {h.name}
                  </div>
                </div>
                <span className="badge neutral" style={{ fontSize: 8.5, flexShrink: 0 }}>
                  {h.exchange_segment === 'IDX_I' ? 'INDEX' : h.exchange_segment === 'BSE_EQ' ? 'BSE' : 'NSE'}
                </span>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

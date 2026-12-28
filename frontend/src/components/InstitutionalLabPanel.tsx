import React, { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, ExternalLink, RefreshCw, ShieldAlert, TrendingDown } from 'lucide-react';

interface FirmCard {
  rank: number;
  firm: string;
  lens: string;
  score: number;
  grade: string;
  key_metric: string;
  strength: string;
  action: string;
}

interface CrisisIndicator {
  name: string;
  reading: string;
  threshold: string;
  score: number;
  status: string;
}

interface CrisisRadar {
  composite_score: number;
  alert_level: string;
  prob_10pct_dd_30d: number;
  prob_10pct_dd_90d: number;
  prob_10pct_dd_12m: number;
  methodology_note: string;
  indicators: CrisisIndicator[];
}

interface ProbScenario {
  id: string;
  name: string;
  category: string;
  base_prob_pct: number;
  live_prob_pct: number;
  headline_count: number;
  sample_headlines: string[];
  portfolio_impact_pct: number;
  portfolio_impact_inr: number;
  survival_status: string;
}

interface RecentEvent {
  title: string;
  published: string;
  link: string;
  matched_scenarios: string[];
}

interface LabPayload {
  overall_score: number;
  overall_grade: string;
  firms: FirmCard[];
  top_upgrades: string[];
  crisis_radar: CrisisRadar;
  recent_events: RecentEvent[];
  news_source: string;
  probability_adjusted_scenarios: ProbScenario[];
  expected_weighted_shock_pct: number;
}

const gradeColor = (grade: string) => {
  if (grade.startsWith('A')) return '#22c55e';
  if (grade.startsWith('B')) return '#38bdf8';
  if (grade.startsWith('C')) return '#f59e0b';
  return '#ef4444';
};

export default function InstitutionalLabPanel() {
  const [lab, setLab] = useState<LabPayload | null>(null);
  const [loading, setLoading] = useState(false);

  const loadLab = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch('/api/portfolio/institutional-lab');
      if (r.ok) {
        setLab(await r.json());
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLab().catch(() => undefined);
  }, [loadLab]);

  if (!lab) {
    return (
      <div className="panel" style={{ marginBottom: 14 }}>
        <div className="panel-title">Institutional 6-Firm Grading &amp; Future Crisis Radar</div>
        <div className="muted mono" style={{ fontSize: 11.5, padding: '14px 0' }}>
          {loading ? 'Running BlackRock, Vanguard, Fidelity, Goldman, JPMorgan & State Street diagnostics + live macro news scan...' : 'Loading institutional lab...'}
        </div>
      </div>
    );
  }

  const cr = lab.crisis_radar;
  const crisisColor =
    cr.alert_level === 'HIGH ALERT'
      ? '#ef4444'
      : cr.alert_level === 'ELEVATED'
      ? '#f59e0b'
      : cr.alert_level === 'WATCH'
      ? '#38bdf8'
      : '#22c55e';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginBottom: 14 }}>
      {/* 1. 6-Firm Institutional Portfolio Grading */}
      <div className="panel" style={{ margin: 0 }}>
        <div className="panel-header" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div>
            <div className="panel-title">
              <ShieldAlert size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: '#38bdf8' }} />
              Institutional Portfolio Grading (6-Firm Research Standard)
            </div>
            <div className="panel-sub">
              Benchmarked across BlackRock, Vanguard, Fidelity, Goldman Sachs, JPMorgan Chase &amp; State Street lenses
            </div>
          </div>
          <div className="controls-row" style={{ gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'rgba(15,23,42,0.8)', border: `1px solid ${gradeColor(lab.overall_grade)}`, borderRadius: 8, padding: '4px 12px' }}>
              <span className="muted" style={{ fontSize: 10.5, textTransform: 'uppercase' }}>Composite Grade</span>
              <strong className="mono" style={{ fontSize: 17, color: gradeColor(lab.overall_grade) }}>{lab.overall_grade}</strong>
              <span className="mono secondary" style={{ fontSize: 11 }}>{lab.overall_score}/100</span>
            </div>
            <button className="btn btn-sm" onClick={loadLab} disabled={loading}>
              <RefreshCw size={12} /> {loading ? 'Refreshing...' : 'Re-Grade'}
            </button>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: 10, marginBottom: 12 }}>
          {lab.firms.map((f) => {
            const c = gradeColor(f.grade);
            return (
              <div
                key={f.firm}
                style={{
                  background: 'rgba(15, 23, 42, 0.65)',
                  border: '1px solid var(--border-subtle)',
                  borderTop: `3px solid ${c}`,
                  borderRadius: 8,
                  padding: 11,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 12.5 }}>{f.rank}. {f.firm}</div>
                    <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{f.lens}</div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <span className="mono" style={{ fontSize: 17, fontWeight: 800, color: c }}>{f.grade}</span>
                    <div className="mono muted" style={{ fontSize: 10 }}>{f.score}/100</div>
                  </div>
                </div>
                <div style={{ height: 5, background: '#1e293b', borderRadius: 4, overflow: 'hidden', marginBottom: 6 }}>
                  <div style={{ width: `${Math.min(100, f.score)}%`, height: '100%', background: c }} />
                </div>
                <div className="mono" style={{ fontSize: 10.5, color: '#cbd5e1', marginBottom: 4 }}>{f.key_metric}</div>
                <div style={{ fontSize: 10.8, color: '#94a3b8', lineHeight: 1.4 }}>{f.action}</div>
              </div>
            );
          })}
        </div>

        <div className="cost-box" style={{ fontSize: 11.5 }}>
          <strong style={{ color: '#38bdf8', textTransform: 'uppercase', fontSize: 10, letterSpacing: '0.06em' }}>
            Top Actions to Upgrade Your Portfolio Grade
          </strong>
          <ul style={{ margin: '5px 0 0 0', paddingLeft: 18, color: '#e2e8f0', lineHeight: 1.5 }}>
            {lab.top_upgrades.map((u, i) => <li key={i}>{u}</li>)}
          </ul>
        </div>
      </div>

      {/* 2. Future Financial Crisis Prediction Radar */}
      <div className="grid-2">
        <div className="panel" style={{ margin: 0 }}>
          <div className="panel-header">
            <div>
              <div className="panel-title">
                <TrendingDown size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: crisisColor }} />
                Future Financial Crisis Early-Warning Radar
              </div>
              <div className="panel-sub">Real-time stress telemetry from VIX, vol spike, correlation, breadth &amp; drawdown</div>
            </div>
            <span className="badge" style={{ background: 'rgba(15,23,42,0.8)', color: crisisColor, border: `1px solid ${crisisColor}` }}>
              {cr.alert_level} ({cr.composite_score}/100)
            </span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 10 }} className="mono">
            <div className="kpi-card" style={{ padding: 9 }}>
              <div className="kpi-label">10%+ Drop (30d)</div>
              <div style={{ fontSize: 17, fontWeight: 800, color: crisisColor }}>{cr.prob_10pct_dd_30d}%</div>
            </div>
            <div className="kpi-card" style={{ padding: 9 }}>
              <div className="kpi-label">10%+ Drop (90d)</div>
              <div style={{ fontSize: 17, fontWeight: 800, color: crisisColor }}>{cr.prob_10pct_dd_90d}%</div>
            </div>
            <div className="kpi-card" style={{ padding: 9 }}>
              <div className="kpi-label">10%+ Drop (12m)</div>
              <div style={{ fontSize: 17, fontWeight: 800, color: '#f8fafc' }}>{cr.prob_10pct_dd_12m}%</div>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {cr.indicators.map((ind) => (
              <div key={ind.name} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11.2, padding: '5px 8px', background: 'rgba(15,23,42,0.5)', borderRadius: 5 }}>
                <div>
                  <span style={{ fontWeight: 600 }}>{ind.name}</span>
                  <div className="muted" style={{ fontSize: 9.8 }}>{ind.threshold}</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span className="mono" style={{ fontWeight: 700 }}>{ind.reading}</span>
                  <span className={`badge ${ind.status === 'RED' ? 'breach' : ind.status === 'AMBER' ? 'warn' : 'pass'}`}>
                    {ind.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 10, marginTop: 8 }}>{cr.methodology_note}</div>
        </div>

        {/* 3. Live Recent Macro Events & Probability Adjustment */}
        <div className="panel" style={{ margin: 0 }}>
          <div className="panel-header">
            <div>
              <div className="panel-title">
                <Activity size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: '#fbbf24' }} />
                Live Macro Events &amp; Crisis Probabilities
              </div>
              <div className="panel-sub">
                Feed: {lab.news_source === 'google_news_rss_live' ? 'Live India/Global Macro RSS (₹0)' : 'Baseline Priors (offline)'} · Weighted Expected Shock:{' '}
                <strong className="loss mono">{lab.expected_weighted_shock_pct}%</strong>
              </div>
            </div>
          </div>

          <div className="table-wrap" style={{ maxHeight: 195, overflowY: 'auto', marginBottom: 10 }}>
            <table>
              <thead>
                <tr>
                  <th>Event Scenario</th>
                  <th className="num">Base %</th>
                  <th className="num">Live %</th>
                  <th className="num">News Hits</th>
                  <th className="num">Est. Shock</th>
                </tr>
              </thead>
              <tbody>
                {lab.probability_adjusted_scenarios.slice(0, 8).map((ps) => (
                  <tr key={ps.id}>
                    <td style={{ fontSize: 11, fontWeight: 600 }}>{ps.name}</td>
                    <td className="num muted">{ps.base_prob_pct}%</td>
                    <td className="num mono" style={{ color: ps.live_prob_pct >= 35 ? '#fbbf24' : '#38bdf8', fontWeight: 700 }}>{ps.live_prob_pct}%</td>
                    <td className="num">{ps.headline_count > 0 ? <span className="badge warn">{ps.headline_count}</span> : '—'}</td>
                    <td className="num loss">{ps.portfolio_impact_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ fontSize: 10, textTransform: 'uppercase', color: '#94a3b8', fontWeight: 700, marginBottom: 4 }}>
            <AlertTriangle size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
            Recent Macro Headlines Driving Probabilities
          </div>
          <div style={{ maxHeight: 120, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 4 }}>
            {lab.recent_events.length === 0 ? (
              <div className="muted" style={{ fontSize: 11 }}>No live RSS headlines fetched right now — using calibrated baseline macro priors.</div>
            ) : lab.recent_events.slice(0, 6).map((ev, i) => (
              <div key={i} style={{ fontSize: 10.8, color: '#cbd5e1', display: 'flex', justifyContent: 'space-between', gap: 8, padding: '3px 6px', background: 'rgba(15,23,42,0.45)', borderRadius: 4 }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{ev.title}</span>
                {ev.link && (
                  <a href={ev.link} target="_blank" rel="noreferrer" style={{ color: '#38bdf8', flexShrink: 0 }} title="Read headline">
                    <ExternalLink size={11} />
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

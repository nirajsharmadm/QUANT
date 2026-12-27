import React from 'react';
import { CalendarDays, Trophy } from 'lucide-react';

interface JournalStats {
  total_filled_orders: number;
  closed_round_trips: number;
  win_rate_pct: number;
  profit_factor: number;
  realized_net_pnl_inr: number;
  total_fees_paid_inr: number;
  by_sector: { sector: string; pnl_inr: number }[];
  monthly_pnl: { month: string; pnl_inr: number }[];
  round_trips: {
    symbol: string;
    sector: string;
    qty: number;
    entry: number;
    exit: number;
    fees_inr: number;
    net_pnl_inr: number;
    closed_at: string;
  }[];
}

interface MacroEvent {
  event: string;
  date: string;
  days_away: string;
  impact: string;
  guidance: string;
}

interface Props {
  journalStats?: JournalStats;
  macroEvents?: MacroEvent[];
}

export default function TradeJournalPanel({ journalStats, macroEvents }: Props) {
  return (
    <div className="grid-equal">
      {journalStats && (
        <div className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <Trophy size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--warn)' }} />
              Realized Trade Journal (FIFO)
            </div>
            <span className="mono muted" style={{ fontSize: 11 }}>
              {journalStats.total_filled_orders} fills · {journalStats.closed_round_trips} closed
            </span>
          </div>
          <div className="kpi-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', marginBottom: 10 }}>
            <div className="kpi-card">
              <div className="kpi-label">Realized P&L</div>
              <div className={`kpi-value ${journalStats.realized_net_pnl_inr >= 0 ? 'gain' : 'loss'}`} style={{ fontSize: 15 }}>
                ₹{journalStats.realized_net_pnl_inr.toFixed(0)}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Win Rate / PF</div>
              <div className="kpi-value" style={{ fontSize: 15 }}>
                {journalStats.win_rate_pct}%
              </div>
              <div className="kpi-sub mono">PF {journalStats.profit_factor}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Total Fees Paid</div>
              <div className="kpi-value warn" style={{ fontSize: 15 }}>
                ₹{journalStats.total_fees_paid_inr.toFixed(0)}
              </div>
            </div>
          </div>
          {journalStats.round_trips.length === 0 ? (
            <div className="muted" style={{ fontSize: 11.5 }}>
              No closed round-trip trades yet — profit factor & monthly heatmap populate automatically as you sell/close positions.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Date</th><th>Symbol</th><th className="num">Qty</th><th className="num">Net P&L</th></tr>
                </thead>
                <tbody>
                  {journalStats.round_trips.slice(0, 6).map((t, i) => (
                    <tr key={i}>
                      <td className="mono secondary">{t.closed_at}</td>
                      <td className="mono"><strong>{t.symbol}</strong></td>
                      <td className="num">{t.qty}</td>
                      <td className={`num ${t.net_pnl_inr >= 0 ? 'gain' : 'loss'}`}>
                        {t.net_pnl_inr >= 0 ? '+' : ''}₹{t.net_pnl_inr.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {macroEvents && macroEvents.length > 0 && (
        <div className="panel">
          <div className="panel-header">
            <div className="panel-title">
              <CalendarDays size={14} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--accent-blue)' }} />
              India Macro & Event Risk Calendar
            </div>
            <span className="badge neutral">RISK RADAR</span>
          </div>
          <div className="proposal-list">
            {macroEvents.map((ev) => (
              <div className="proposal-card" key={ev.event}>
                <div className="proposal-top">
                  <strong>{ev.event}</strong>
                  <span className={`badge ${ev.impact === 'HIGH' ? 'warn' : 'neutral'}`}>
                    {ev.impact} {ev.days_away !== '—' ? `· ${ev.days_away}d` : ''}
                  </span>
                </div>
                <div className="mono muted" style={{ fontSize: 11 }}>{ev.date}</div>
                <div className="secondary" style={{ fontSize: 11.5 }}>{ev.guidance}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

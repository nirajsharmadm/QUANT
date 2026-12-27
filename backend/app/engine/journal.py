"""Realized Trade Journal & Performance Attribution analytics from executed orders."""

from __future__ import annotations

from typing import Any, Dict, List
from app.core.models import Order, OrderStatus, Side
from app.core.universe import UNIVERSE_BY_SYMBOL


def compute_trade_journal_stats(orders: List[Order]) -> Dict[str, Any]:
    """Reconstruct realized FIFO round-trip trades and compute institutional stats from SQLite orders."""
    filled = [o for o in orders if o.status == OrderStatus.FILLED]
    filled.sort(key=lambda o: o.created_at)

    open_lots: Dict[str, List[Dict[str, float]]] = {}
    round_trips: List[Dict[str, Any]] = []
    by_sector: Dict[str, float] = {}
    monthly_pnl: Dict[str, float] = {}

    for o in filled:
        if o.side == Side.BUY:
            open_lots.setdefault(o.symbol, []).append(
                {
                    "qty": float(o.quantity),
                    "price": float(o.price),
                    "fee_per_share": (o.cost_breakdown.total_charges / max(o.quantity, 1)) if o.cost_breakdown else 0.0,
                }
            )
        else:
            rem = float(o.quantity)
            sell_fee_ps = (o.cost_breakdown.total_charges / max(o.quantity, 1)) if o.cost_breakdown else 0.0
            lots = open_lots.get(o.symbol, [])
            spec = UNIVERSE_BY_SYMBOL.get(o.symbol)
            sector = spec.sector if spec else "Other"
            month = o.created_at[:7]
            while rem > 0 and lots:
                lot = lots[0]
                matched = min(rem, lot["qty"])
                gross = (o.price - lot["price"]) * matched
                fees = (lot["fee_per_share"] + sell_fee_ps) * matched
                net = gross - fees
                round_trips.append(
                    {
                        "symbol": o.symbol,
                        "sector": sector,
                        "qty": int(matched),
                        "entry": round(lot["price"], 2),
                        "exit": round(o.price, 2),
                        "fees_inr": round(fees, 2),
                        "net_pnl_inr": round(net, 2),
                        "closed_at": o.created_at[:10],
                    }
                )
                by_sector[sector] = round(by_sector.get(sector, 0.0) + net, 2)
                monthly_pnl[month] = round(monthly_pnl.get(month, 0.0) + net, 2)
                lot["qty"] -= matched
                rem -= matched
                if lot["qty"] <= 1e-6:
                    lots.pop(0)

    wins = [t["net_pnl_inr"] for t in round_trips if t["net_pnl_inr"] > 0]
    losses = [t["net_pnl_inr"] for t in round_trips if t["net_pnl_inr"] <= 0]
    total_fees = sum(o.cost_breakdown.total_charges for o in filled if o.cost_breakdown)
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (gross_profit / max(gross_loss, 1e-9)) if gross_loss > 0 else (9.99 if gross_profit > 0 else 0.0)

    return {
        "total_filled_orders": len(filled),
        "closed_round_trips": len(round_trips),
        "win_rate_pct": round((len(wins) / max(len(round_trips), 1)) * 100.0, 1) if round_trips else 0.0,
        "profit_factor": round(min(pf, 9.99), 2),
        "realized_net_pnl_inr": round(sum(t["net_pnl_inr"] for t in round_trips), 2),
        "total_fees_paid_inr": round(total_fees, 2),
        "by_sector": [{"sector": k, "pnl_inr": v} for k, v in sorted(by_sector.items(), key=lambda kv: kv[1], reverse=True)],
        "monthly_pnl": [{"month": k, "pnl_inr": v} for k, v in sorted(monthly_pnl.items())],
        "round_trips": round_trips[-25:][::-1],
    }

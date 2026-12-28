"""Open-position Exit, Trailing Stop-Loss & Profit-Protection Trigger Engine."""

from __future__ import annotations

from typing import Any, Dict, List
import pandas as pd

from app.core.models import Position


def evaluate_exit_triggers(
    positions: List[Position],
    ohlc_history: Dict[str, pd.DataFrame],
) -> List[Dict[str, Any]]:
    """Inspect every open position for stop-loss breaches, profit targets, trailing stops, or trend flips."""
    triggers: List[Dict[str, Any]] = []

    for p in positions:
        if p.quantity <= 0:
            continue

        # 1. Hard stop-loss hit
        if p.stop_loss and p.ltp <= p.stop_loss:
            triggers.append(
                {
                    "symbol": p.symbol,
                    "trigger_type": "STOP_LOSS_HIT",
                    "urgency": "CRITICAL",
                    "recommended_action": f"EXIT ALL ({p.quantity} qty)",
                    "ltp": p.ltp,
                    "level": p.stop_loss,
                    "pnl_pct": p.unrealized_pnl_pct,
                    "message": f"Stop-loss breached at ₹{p.stop_loss:,.2f} (LTP ₹{p.ltp:,.2f}, P&L {p.unrealized_pnl_pct:+.2f}%). Protect capital now.",
                    "whatsapp_priority": True,
                }
            )
            continue

        # 2. Target hit -> book profits
        if p.target and p.ltp >= p.target:
            triggers.append(
                {
                    "symbol": p.symbol,
                    "trigger_type": "TARGET_HIT",
                    "urgency": "HIGH",
                    "recommended_action": f"BOOK 50-100% ({p.quantity} qty)",
                    "ltp": p.ltp,
                    "level": p.target,
                    "pnl_pct": p.unrealized_pnl_pct,
                    "message": f"Target ₹{p.target:,.2f} reached (LTP ₹{p.ltp:,.2f}, P&L {p.unrealized_pnl_pct:+.2f}%). Book profit or trail SL tight.",
                    "whatsapp_priority": True,
                }
            )
            continue

        # 3. Trailing stop-loss recommendations
        if p.unrealized_pnl_pct >= 6.0 and p.sector != "Fixed Income":
            trail = round(p.avg_price * 1.03, 2)
            if not p.stop_loss or p.stop_loss < trail:
                triggers.append(
                    {
                        "symbol": p.symbol,
                        "trigger_type": "TRAIL_STOP_LOCK_PROFIT",
                        "urgency": "MEDIUM",
                        "recommended_action": f"RAISE SL TO ₹{trail:,.2f}",
                        "ltp": p.ltp,
                        "level": trail,
                        "pnl_pct": p.unrealized_pnl_pct,
                        "message": f"Up {p.unrealized_pnl_pct:+.2f}%. Raise stop-loss to ₹{trail:,.2f} to lock at least +3% profit.",
                        "whatsapp_priority": True,
                    }
                )
        elif p.unrealized_pnl_pct >= 3.0 and p.sector != "Fixed Income":
            breakeven = round(p.avg_price * 1.004, 2)  # covers Indian STT/stamp/slippage
            if not p.stop_loss or p.stop_loss < breakeven:
                triggers.append(
                    {
                        "symbol": p.symbol,
                        "trigger_type": "TRAIL_TO_BREAKEVEN",
                        "urgency": "MEDIUM",
                        "recommended_action": f"MOVE SL TO ₹{breakeven:,.2f}",
                        "ltp": p.ltp,
                        "level": breakeven,
                        "pnl_pct": p.unrealized_pnl_pct,
                        "message": f"Up {p.unrealized_pnl_pct:+.2f}%. Move SL to ₹{breakeven:,.2f} (fee-adjusted breakeven) for a risk-free trade.",
                        "whatsapp_priority": False,
                    }
                )

        # 4. Fast technical trend reversal guard (avoids recomputing full indicator suite per tick)
        ohlc = ohlc_history.get(p.symbol)
        if ohlc is not None and len(ohlc) >= 30 and p.sector not in ("Fixed Income", "Commodities"):
            try:
                close = ohlc["close"].astype(float)
                ema12 = float(close.ewm(span=12, adjust=False).mean().iloc[-1])
                ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
                ema26 = float(close.ewm(span=26, adjust=False).mean().iloc[-1])
                last_c = float(close.iloc[-1])
                is_bear = last_c < ema21 and ema12 < ema26
                if is_bear and p.unrealized_pnl_pct < 1.5:
                    triggers.append(
                        {
                            "symbol": p.symbol,
                            "trigger_type": "SUPERTREND_REVERSAL",
                            "urgency": "HIGH",
                            "recommended_action": "REVIEW / TIGHTEN SL",
                            "ltp": p.ltp,
                            "level": round(ema21, 2),
                            "pnl_pct": p.unrealized_pnl_pct,
                            "message": f"Trend flipped BEAR (below EMA21 ₹{ema21:,.2f}) while P&L is {p.unrealized_pnl_pct:+.2f}%. Avoid holding losers.",
                            "whatsapp_priority": True,
                        }
                    )
            except Exception:
                pass

    urgency_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    triggers.sort(key=lambda t: urgency_rank.get(t["urgency"], 9))
    return triggers

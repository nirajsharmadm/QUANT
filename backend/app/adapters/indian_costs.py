"""Realistic Indian statutory transaction costs (including CNC DP charges!) + US Global mode."""

from __future__ import annotations

from app.core.models import CostBreakdown, Segment, Side


# Standard Indian CDSL DP charge on CNC delivery SELL: ₹13.50 + 18% GST = ₹15.93
DEFAULT_DP_CHARGE_INR = 15.93


def calculate_indian_costs(
    segment: Segment,
    side: Side,
    quantity: int,
    price: float,
    slippage_bps: float = 3.0,
    include_dp_charge: bool = True,
    market: str = "IN",
) -> CostBreakdown:
    """Compute realistic Zerodha/discount-broker statutory charges in INR (or zero-STT US mode)."""
    turnover = max(float(quantity) * float(price), 0.0)
    if turnover == 0.0:
        return CostBreakdown(
            turnover=0.0,
            brokerage=0.0,
            stt=0.0,
            exchange_txn=0.0,
            sebi_fee=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charges=0.0,
            slippage=0.0,
            total_charges=0.0,
            total_bps=0.0,
        )

    # US / Global mode (commission-free ETFs/stocks, tiny SEC/TAF proxy on sells)
    if market.upper() != "IN":
        brokerage = 0.0
        stt = 0.0
        exchange_txn = turnover * 0.0000278 if side == Side.SELL else 0.0
        sebi_fee = 0.0
        stamp_duty = 0.0
        gst = 0.0
        dp_charges = 0.0
        slippage = turnover * (slippage_bps / 10_000.0)
        total = exchange_txn + slippage
        return CostBreakdown(
            turnover=round(turnover, 2),
            brokerage=0.0,
            stt=0.0,
            exchange_txn=round(exchange_txn, 2),
            sebi_fee=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charges=0.0,
            slippage=round(slippage, 2),
            total_charges=round(total, 2),
            total_bps=round((total / turnover) * 10_000.0, 2),
        )

    dp_charges = 0.0
    if segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.BOND, Segment.COMM):
        brokerage = 0.0  # Zero delivery brokerage (discount broker standard)
        stt = turnover * 0.001  # 0.1% on both buy & sell (equity delivery)
        if segment in (Segment.ETF, Segment.BOND):
            stt = turnover * 0.00001 if side == Side.SELL else 0.0
        exchange_txn = turnover * 0.0000297  # NSE eq txn charge
        stamp_duty = turnover * 0.00015 if side == Side.BUY else 0.0
        # DP charges apply once per scrip per day on CNC delivery SELL (critical for ₹10K accounts!)
        if include_dp_charge and side == Side.SELL and segment in (Segment.EQ_DELIVERY, Segment.ETF, Segment.COMM):
            dp_charges = DEFAULT_DP_CHARGE_INR
    elif segment == Segment.EQ_INTRADAY:
        brokerage = min(20.0, turnover * 0.0003)
        stt = turnover * 0.00025 if side == Side.SELL else 0.0
        exchange_txn = turnover * 0.0000297
        stamp_duty = turnover * 0.00003 if side == Side.BUY else 0.0
    elif segment == Segment.FUT:
        brokerage = min(20.0, turnover * 0.0003)
        stt = turnover * 0.0002 if side == Side.SELL else 0.0
        exchange_txn = turnover * 0.0000173
        stamp_duty = turnover * 0.00002 if side == Side.BUY else 0.0
    else:  # OPT
        brokerage = 20.0
        stt = turnover * 0.001 if side == Side.SELL else 0.0
        exchange_txn = turnover * 0.0003503
        stamp_duty = turnover * 0.00003 if side == Side.BUY else 0.0

    sebi_fee = turnover * 0.000001  # ₹10 per crore
    gst = 0.18 * (brokerage + exchange_txn + sebi_fee)
    slippage = turnover * (slippage_bps / 10_000.0)
    total = brokerage + stt + exchange_txn + sebi_fee + stamp_duty + gst + dp_charges + slippage

    return CostBreakdown(
        turnover=round(turnover, 2),
        brokerage=round(brokerage, 2),
        stt=round(stt, 2),
        exchange_txn=round(exchange_txn, 2),
        sebi_fee=round(sebi_fee, 2),
        stamp_duty=round(stamp_duty, 2),
        gst=round(gst, 2),
        dp_charges=round(dp_charges, 2),
        slippage=round(slippage, 2),
        total_charges=round(total, 2),
        total_bps=round((total / turnover) * 10_000.0, 2),
    )

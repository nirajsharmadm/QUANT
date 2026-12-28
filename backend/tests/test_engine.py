"""Core verification suite for QUANT risk math, Greeks, Indian costs, optimizer, backtester & paper broker."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.free_data import FreeIndianMarketDataAdapter
from app.adapters.indian_costs import calculate_indian_costs
from app.adapters.paper_broker import PaperBroker
from app.core.config import RiskConfig
from app.core.models import OrderStatus, Segment, Side
from app.core.universe import TRADABLE_SYMBOLS
from app.engine.backtest import run_backtest
from app.engine.greeks import bs_price_and_greeks, build_option_chain_snapshot, compute_strategy_payoff, implied_volatility
from app.engine.optimizer import optimize_portfolio
from app.engine.regime import detect_market_regime
from app.engine.risk import compute_portfolio_risk_snapshot, pre_trade_risk_check, run_stress_tests
from app.engine.signals import generate_signals


def test_indian_statutory_costs() -> None:
    deliv = calculate_indian_costs(Segment.EQ_DELIVERY, Side.BUY, 100, 1000.0)
    assert deliv.turnover == 100_000.0
    assert deliv.brokerage == 0.0
    assert deliv.stt == 100.0  # 0.1%
    assert deliv.total_charges > deliv.stt

    opt = calculate_indian_costs(Segment.OPT, Side.SELL, 75, 120.0)
    assert opt.brokerage == 20.0
    assert opt.stt > 0.0


def test_black_scholes_greeks_and_iv_roundtrip() -> None:
    ce = bs_price_and_greeks(spot=24150, strike=24200, time_to_expiry_years=7 / 365, risk_free_rate=0.0675, iv=0.14, option_type="CE")
    pe = bs_price_and_greeks(spot=24150, strike=24200, time_to_expiry_years=7 / 365, risk_free_rate=0.0675, iv=0.14, option_type="PE")
    assert 0.0 < ce["delta"] < 1.0
    assert -1.0 < pe["delta"] < 0.0
    assert ce["gamma"] > 0.0
    assert ce["vega"] > 0.0

    solved_iv = implied_volatility(ce["price"], 24150, 24200, 7 / 365, 0.0675, "CE")
    assert abs(solved_iv - 0.14) < 0.005

    chain = build_option_chain_snapshot("NIFTY50", 24150, vix_pct=14.0, days_to_expiry=7)
    assert len(chain["chain"]) == 13
    assert chain["pcr_oi"] > 0

    payoff = compute_strategy_payoff(
        spot=24150,
        legs=[
            {"option_type": "CE", "side": "SELL", "strike": 24400, "premium": 85.0, "lots": 1},
            {"option_type": "PE", "side": "SELL", "strike": 23900, "premium": 92.0, "lots": 1},
        ],
        lot_size=75,
    )
    assert len(payoff["curve"]) > 20
    assert payoff["max_profit_inr"] > 0


def test_risk_stress_signals_and_paper_broker() -> None:
    cfg = RiskConfig(initial_capital_inr=1_000_000.0)
    data = FreeIndianMarketDataAdapter(provider="synthetic")
    broker = PaperBroker(cfg, data.quotes)
    returns_df = data.get_returns()
    positions = broker.get_positions(data.quotes)
    assert len(positions) >= 5

    snapshot, comp_var = compute_portfolio_risk_snapshot(
        positions,
        broker.cash_inr,
        broker.realized_pnl_inr,
        returns_df,
        cfg,
        broker.equity_curve,
        broker.get_day_pnl(data.quotes),
    )
    assert snapshot.nav_inr > 0
    assert snapshot.var_99_1d_pct >= snapshot.var_95_1d_pct
    assert snapshot.cvar_99_1d_pct >= 0.0
    assert len(comp_var) > 0

    stress = run_stress_tests(positions, snapshot.nav_inr)
    assert len(stress) == 12
    stress_ids = {s.id for s in stress}
    assert {"tariff_war", "geopolitical_war", "political_instability"}.issubset(stress_ids)
    assert all(s.playbook for s in stress)
    assert any(s.id == "covid_2020" for s in stress)

    regime = detect_market_regime(returns_df, data.prices_df, data.india_vix)
    assert regime.label in ("LOW_VOL_BULL", "HIGH_VOL_BULL", "SIDEWAYS_MEAN_REV", "RISK_OFF_BEAR")

    signals = generate_signals(data.prices_df, data.ohlc_history, data.quotes, regime, snapshot.nav_inr, cfg)
    assert len(signals) == len(TRADABLE_SYMBOLS)

    # Pre-trade risk gate should block absurd oversized BUY
    checks = pre_trade_risk_check("RELIANCE", Side.BUY, 5000, 1285.0, positions, broker.cash_inr, snapshot.nav_inr, cfg)
    assert any(not c.passed and c.severity == "BLOCK" for c in checks)

    # Stage & approve a valid order
    order = broker.stage_or_execute_order("ITC", Side.BUY, 10, data.quotes, rationale="Test order")
    assert order.status == OrderStatus.PENDING_APPROVAL
    approved = broker.approve_order(order.order_id, data.quotes)
    assert approved.status == OrderStatus.FILLED


def test_optimizer_and_backtester() -> None:
    data = FreeIndianMarketDataAdapter(provider="synthetic")
    returns_df = data.get_returns()
    opt = optimize_portfolio(returns_df, TRADABLE_SYMBOLS[:8], method="max_sharpe", max_weight=0.30)
    total_w = sum(a["weight_pct"] for a in opt["allocations"])
    assert 99.5 <= total_w <= 100.5

    bt = run_backtest(data.prices_df, strategy="momentum_rotation", initial_capital=1_000_000.0, lookback=20, top_n=4)
    assert bt["final_equity_inr"] > 0
    assert bt["total_costs_inr"] > 0
    assert len(bt["curve"]) > 10


def test_live_broker_adapters_and_market_hours() -> None:
    from app.adapters.live_brokers import get_broker_adapter, list_all_brokers_status
    from app.core.market_hours import get_indian_market_status

    brokers = list_all_brokers_status()
    ids = {b["id"] for b in brokers}
    assert {"paper", "kite", "dhan", "angel", "upstox", "fyers"}.issubset(ids)

    kite = get_broker_adapter("kite")
    assert kite is not None
    ping = kite.ping()
    assert ping["id"] == "kite"
    assert "status" in ping

    session = get_indian_market_status()
    assert session["exchange"] == "NSE"
    assert isinstance(session["is_open"], bool)


def test_sqlite_persistence_roundtrip(tmp_path) -> None:
    from app.core.storage import QuantDatabase

    db_file = tmp_path / "test_quant.db"
    db = QuantDatabase(db_path=db_file)
    cfg = RiskConfig(initial_capital_inr=1_250_000.0, max_sector_exposure_pct=40.0)
    db.save_config(cfg)

    data = FreeIndianMarketDataAdapter(provider="synthetic")
    broker1 = PaperBroker(cfg, data.quotes, db=db)
    order = broker1.stage_or_execute_order("ITC", Side.BUY, 15, data.quotes, rationale="Durable trade")
    broker1.approve_order(order.order_id, data.quotes)
    broker1.record_equity_point(data.quotes)
    cash_after = broker1.cash_inr
    orders_count = len(broker1.orders)
    eq_len = len(broker1.equity_curve)

    # Simulate process restart with brand-new QuantDatabase & PaperBroker instances
    db2 = QuantDatabase(db_path=db_file)
    loaded_cfg = db2.load_config()
    assert loaded_cfg is not None
    assert loaded_cfg.initial_capital_inr == 1_250_000.0
    assert loaded_cfg.max_sector_exposure_pct == 40.0

    broker2 = PaperBroker(loaded_cfg, data.quotes, db=db2)
    assert abs(broker2.cash_inr - cash_after) < 1e-4
    assert len(broker2.orders) == orders_count
    assert len(broker2.equity_curve) == eq_len
    assert any(o.order_id == order.order_id and o.status == OrderStatus.FILLED for o in broker2.orders)

    # Verify signal journal logging
    regime = detect_market_regime(data.get_returns(), data.prices_df, data.india_vix)
    sigs = generate_signals(data.prices_df, data.ohlc_history, data.quotes, regime, broker2.get_nav(data.quotes), loaded_cfg)
    logged = db2.log_signals(sigs[:4], regime.label)
    assert logged == 4
    journal = db2.load_signal_journal(limit=10)
    assert len(journal) == 4
    assert db2.get_stats()["counts"]["signal_journal"] == 4


def test_zero_cost_alerts_and_history(tmp_path) -> None:
    from app.core.alerts import AlertDispatcher
    from app.core.storage import QuantDatabase

    dispatcher = AlertDispatcher()
    status = dispatcher.get_status()
    assert status["cost"] == "₹0 / month"
    ch_ids = {c["id"] for c in status["channels"]}
    assert {"in_app", "telegram", "discord", "webhook"}.issubset(ch_ids)

    cfg = RiskConfig(initial_capital_inr=1_000_000.0)
    data = FreeIndianMarketDataAdapter(provider="synthetic")
    broker = PaperBroker(cfg, data.quotes)
    returns_df = data.get_returns()
    positions = broker.get_positions(data.quotes)
    risk, _ = compute_portfolio_risk_snapshot(
        positions, broker.cash_inr, broker.realized_pnl_inr, returns_df, cfg, broker.equity_curve, 0.0
    )
    regime = detect_market_regime(returns_df, data.prices_df, data.india_vix)
    signals = generate_signals(data.prices_df, data.ohlc_history, data.quotes, regime, risk.nav_inr, cfg)

    first = dispatcher.evaluate_triggers(risk, signals, force=True)
    # Cooldown should suppress duplicate alerts immediately when force=False
    second = dispatcher.evaluate_triggers(risk, signals, force=False)
    assert len(second) == 0

    db = QuantDatabase(db_path=tmp_path / "alerts.db")
    for rec in first:
        db.log_alert(rec)
    history = db.load_alert_history(limit=20)
    assert len(history) == len(first)


def test_option_skew_max_pain_and_intraday_scanner() -> None:
    from app.engine.scanner import run_intraday_scanner

    chain = build_option_chain_snapshot("NIFTY50", 24150, vix_pct=13.5, days_to_expiry=7)
    assert "max_pain_strike" in chain
    assert "skew_series" in chain
    assert len(chain["skew_series"]) == len(chain["chain"])
    assert any(row["strike"] == chain["max_pain_strike"] for row in chain["chain"])

    data = FreeIndianMarketDataAdapter(provider="synthetic")
    scan = run_intraday_scanner(data.prices_df, data.ohlc_history, data.quotes)
    assert len(scan) == len(TRADABLE_SYMBOLS)
    assert scan[0]["heat_score"] >= scan[-1]["heat_score"]
    assert "setup" in scan[0] and "bias" in scan[0]


def test_indicators_depth_exits_whatsapp_and_privacy() -> None:
    from app.core.alerts import AlertDispatcher, build_wa_me_link
    from app.core.privacy import mask_phone, verify_pin
    from app.engine.exit_triggers import evaluate_exit_triggers
    from app.engine.indicators import compute_full_indicators, simulate_market_depth
    from app.core.models import Position

    data = FreeIndianMarketDataAdapter(provider="synthetic")
    ind = compute_full_indicators(data.ohlc_history["RELIANCE"], "RELIANCE", tail=60)
    assert ind["verdict"] in ("STRONG_BUY", "BUY", "NEUTRAL", "SELL", "STRONG_SELL")
    assert "supertrend_dir" in ind["latest"]
    assert "adx_14" in ind["latest"]
    assert "ichimoku_bias" in ind["latest"]
    assert "squeeze_on" in ind["latest"]
    assert "standard" in ind["pivots"] and "camarilla" in ind["pivots"]
    assert len(ind["series"]) == 60

    depth = simulate_market_depth("RELIANCE", 1285.0, 900_000)
    assert len(depth["bids"]) == 5 and len(depth["asks"]) == 5
    assert depth["pressure"] in ("BUYERS", "SELLERS", "BALANCED")

    # Exit triggers: stop-loss hit & trailing profit lock
    pos_sl = Position(
        symbol="ITC", name="ITC", sector="FMCG", segment=Segment.EQ_DELIVERY,
        quantity=10, avg_price=480.0, ltp=445.0, market_value=4450.0, weight_pct=10.0,
        unrealized_pnl=-350.0, unrealized_pnl_pct=-7.29, day_pnl=-20.0, stop_loss=450.0, target=520.0,
    )
    pos_win = Position(
        symbol="BEL", name="BEL", sector="Defence", segment=Segment.EQ_DELIVERY,
        quantity=20, avg_price=280.0, ltp=301.0, market_value=6020.0, weight_pct=15.0,
        unrealized_pnl=420.0, unrealized_pnl_pct=7.5, day_pnl=50.0, stop_loss=270.0, target=325.0,
    )
    exits = evaluate_exit_triggers([pos_sl, pos_win], data.ohlc_history)
    types = {e["trigger_type"] for e in exits}
    assert "STOP_LOSS_HIT" in types
    assert "TRAIL_STOP_LOCK_PROFIT" in types

    # 7-gate conviction fields on signals
    cfg = RiskConfig(initial_capital_inr=10_000.0)
    regime = detect_market_regime(data.get_returns(), data.prices_df, data.india_vix)
    sigs = generate_signals(data.prices_df, data.ohlc_history, data.quotes, regime, 10_000.0, cfg)
    assert len(sigs) >= 20
    assert all(0 <= s.gates_passed <= s.gates_total == 7 for s in sigs)
    assert all(s.conviction_tier in ("A+_TRIGGER", "A_WATCH", "B_HOLD", "FILTERED_OUT") for s in sigs)
    assert any(s.affordable_10k for s in sigs)

    # WhatsApp-first alerts & privacy helpers
    dispatcher = AlertDispatcher()
    st = dispatcher.get_status()
    assert st["priority_channel"] == "whatsapp"
    assert st["channels"][0]["id"] == "whatsapp"
    assert st["cost"] == "₹0 / month"
    link = build_wa_me_link("Test QUANT Alert", "919876543210")
    assert link.startswith("https://wa.me/919876543210?text=")
    assert mask_phone("919876543210") == "********3210"
    assert verify_pin("") is True


def test_phase7_institutional_upgrades() -> None:
    import os
    from app.adapters.fundamentals import FundamentalsProvider
    from app.adapters.live_brokers import get_broker_adapter
    from app.core.market_hours import get_us_market_status
    from app.core.models import Order, OrderType
    from app.core.privacy import issue_session_token, verify_pin, verify_session_token
    from app.engine.backtest_7gate import run_seven_gate_backtest
    from app.engine.journal import compute_trade_journal_stats
    from app.engine.mtf import compute_mtf_confluence

    # 1. CNC DP charge on India delivery SELL vs US zero-STT mode
    sell_in = calculate_indian_costs(Segment.EQ_DELIVERY, Side.SELL, 10, 150.0, include_dp_charge=True, market="IN")
    buy_in = calculate_indian_costs(Segment.EQ_DELIVERY, Side.BUY, 10, 150.0, include_dp_charge=True, market="IN")
    sell_us = calculate_indian_costs(Segment.EQ_DELIVERY, Side.SELL, 10, 150.0, market="US")
    assert sell_in.dp_charges == 15.93
    assert buy_in.dp_charges == 0.0
    assert sell_us.stt == 0.0 and sell_us.dp_charges == 0.0

    # 2. IV metrics & 7-Gate bar-by-bar historical backtester
    data = FreeIndianMarketDataAdapter(provider="synthetic")
    ivm = data.get_iv_metrics()
    assert 0.0 <= ivm["iv_rank"] <= 100.0
    assert 0.0 <= ivm["iv_percentile"] <= 100.0

    bt7 = run_seven_gate_backtest(
        data.ohlc_history["RELIANCE"], "RELIANCE", initial_capital=10_000.0, min_gates=4, include_dp_charge=True
    )
    assert bt7["dp_charges_included"] is True
    assert bt7["edge_status"] in ("EDGE_VERIFIED", "BORDERLINE", "NO_EDGE_FILTERED", "INSUFFICIENT_TRADES")
    assert "profit_factor" in bt7 and "expectancy_per_trade_inr" in bt7

    # 3. MTF confluence
    mtf = compute_mtf_confluence("RELIANCE", data.ohlc_history["RELIANCE"])
    assert mtf["overall_alignment"] in ("STRONG_BULL", "BULL", "MIXED", "BEAR", "STRONG_BEAR")
    assert len(mtf["timeframes"]) == 3

    # 4. Fundamentals offline mode & macro events
    fp = FundamentalsProvider()
    gold_f = fp.get_fundamentals("GOLDBEES", allow_network=False)
    assert gold_f["earnings_safe"] is True
    assert len(fp.get_macro_events()) >= 2

    # 5. Live broker dry-run safety cap
    dhan = get_broker_adapter("dhan")
    assert dhan is not None
    dr_ok = dhan.dry_run_order("TATASTEEL", Side.BUY, Segment.EQ_DELIVERY, 10, 150.0)
    dr_big = dhan.dry_run_order("RELIANCE", Side.BUY, Segment.EQ_DELIVERY, 50, 1300.0)
    assert dr_ok["within_max_order_cap"] is True
    assert dr_big["within_max_order_cap"] is False
    assert dr_ok["would_route"] is False  # dry-run safety active

    # 6. FIFO Trade Journal stats
    o_buy = Order(
        order_id="T1", symbol="ITC", side=Side.BUY, segment=Segment.EQ_DELIVERY,
        quantity=10, order_type=OrderType.MARKET, price=450.0, estimated_value=4500.0,
        status=OrderStatus.FILLED, cost_breakdown=calculate_indian_costs(Segment.EQ_DELIVERY, Side.BUY, 10, 450.0),
        created_at="2026-12-01T10:00:00+00:00",
    )
    o_sell = Order(
        order_id="T2", symbol="ITC", side=Side.SELL, segment=Segment.EQ_DELIVERY,
        quantity=10, order_type=OrderType.MARKET, price=490.0, estimated_value=4900.0,
        status=OrderStatus.FILLED, cost_breakdown=calculate_indian_costs(Segment.EQ_DELIVERY, Side.SELL, 10, 490.0),
        created_at="2026-12-10T10:00:00+00:00",
    )
    js = compute_trade_journal_stats([o_buy, o_sell])
    assert js["closed_round_trips"] == 1
    assert js["realized_net_pnl_inr"] > 300.0

    # 7. Enforced HMAC PIN token verification
    prev = os.environ.get("QUANT_ACCESS_PIN")
    os.environ["QUANT_ACCESS_PIN"] = "4321"
    try:
        assert verify_pin("4321") is True
        assert verify_pin("0000") is False
        tok = issue_session_token()
        assert verify_session_token(tok) is True
        assert verify_session_token("bad-token") is False
    finally:
        if prev is None:
            os.environ.pop("QUANT_ACCESS_PIN", None)
        else:
            os.environ["QUANT_ACCESS_PIN"] = prev

    # 8. US market hours helper
    us = get_us_market_status()
    assert us["market"] == "US" and us["currency"] == "USD"


def test_dhan_scrip_master_and_adapter(tmp_path) -> None:
    from app.adapters.dhan_client import DhanHQClient, DhanScripMaster
    from app.adapters.live_brokers import get_broker_adapter

    sample_csv = "\n".join(
        [
            "SEM_EXM_EXCH_ID,SEM_SEGMENT,SEM_SMST_SECURITY_ID,SEM_TRADING_SYMBOL,SEM_INSTRUMENT_NAME",
            "NSE,E,2885,RELIANCE-EQ,EQUITY",
            "NSE,E,3499,TATASTEEL,EQUITY",
            "NSE,E,10576,NIFTYBEES,ETF",
            "NSE,I,13,NIFTY,INDEX",
        ]
    )
    csv_path = tmp_path / "dhan_master.csv"
    csv_path.write_text(sample_csv, encoding="utf-8")

    master = DhanScripMaster(cache_path=csv_path)
    rel = master.lookup("RELIANCE")
    assert rel is not None and rel["security_id"] == "2885" and rel["exchange_segment"] == "NSE_EQ"
    ts = master.lookup("TATASTEEL")
    assert ts is not None and ts["security_id"] == "3499"
    nb = master.lookup("NIFTYBEES")
    assert nb is not None and nb["security_id"] == "10576"
    idx = master.lookup("NIFTY50")
    assert idx is not None and idx["security_id"] == "13" and idx["exchange_segment"] == "IDX_I"

    client = DhanHQClient(scrip_master=master)
    st = client.get_status()
    assert st["broker"] == "dhan"
    assert st["scrip_master"]["indexed_symbols"] >= 4

    # Safe unconfigured test
    adapter = get_broker_adapter("dhan")
    assert adapter is not None
    payload = adapter.build_order_payload("RELIANCE", Side.BUY, Segment.EQ_DELIVERY, 2, 1285.0)
    assert payload["exchangeSegment"] == "NSE_EQ"
    assert payload["productType"] == "CNC"
    assert "correlationId" in payload

    # Verify .env updater preserves existing lines cleanly
    import os
    from app.adapters.dhan_client import update_dhan_credentials

    env_file = tmp_path / ".env"
    env_file.write_text("QUANT_MODE=paper\nDHAN_CLIENT_ID=old_id\n", encoding="utf-8")
    prev_id, prev_tok = os.environ.get("DHAN_CLIENT_ID"), os.environ.get("DHAN_ACCESS_TOKEN")
    try:
        res = update_dhan_credentials(client_id="new_id", access_token="dummy_tok_12345", persist_env=True, env_path=env_file)
        assert res["saved_to_env"] is True
        text = env_file.read_text(encoding="utf-8")
        assert "QUANT_MODE=paper" in text
        assert "DHAN_CLIENT_ID=new_id" in text
        assert "DHAN_ACCESS_TOKEN=dummy_tok_12345" in text
    finally:
        if prev_id is None:
            os.environ.pop("DHAN_CLIENT_ID", None)
        else:
            os.environ["DHAN_CLIENT_ID"] = prev_id
        if prev_tok is None:
            os.environ.pop("DHAN_ACCESS_TOKEN", None)
        else:
            os.environ["DHAN_ACCESS_TOKEN"] = prev_tok

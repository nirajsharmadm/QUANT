# QUANT — Indian Market Quant Trading Terminal

An institutional, **Aladdin-inspired** quantitative research, risk analytics, F&O Greeks, backtesting, and semi-automated paper-trading terminal built specifically for **Indian markets (NSE Equities, Index & Stock F&O, ETFs, Gold/Commodities & Liquid hedges)**.

> **Disclaimer:** QUANT is a research, risk-management, and paper-trading platform. It does not guarantee profits or provide SEBI-registered investment advice. Always validate strategies out-of-sample and start with paper trading before connecting live capital.

---

## Core Modules

1. **Aladdin Risk & Stress Engine (`backend/app/engine/risk.py`)**
   - Parametric, Historical & **Monte Carlo (5,000 correlated paths) VaR** (95% / 99%), **CVaR / Expected Shortfall**, and **10-Day Basel VaR**.
   - **Component VaR** (risk contribution % per holding), Diversification Ratio, Portfolio Beta vs NIFTY 50, Sharpe, Sortino, Calmar, and Drawdown tracking.
   - **Factor Exposure Decomposition** (Market, Momentum, Quality, Value, Size, Rates).
   - **India-Specific Stress Testing**: *2020 COVID Liquidity Shock*, *2008 GFC*, *RBI Hawkish Surprise (+75 bps)*, *FII Outflow & INR Slide*, *Crude Oil Spike (+35%)*, and *Election Event Volatility Spike*.
   - **Pre-Trade Risk Gatekeeper**: Every order is checked against buying power, circuit breakers, single-position concentration, and sector exposure caps before approval.

2. **F&O Options & Greeks Engine (`backend/app/engine/greeks.py`)**
   - Black-Scholes-Merton pricing & Greeks (Delta, Gamma, Theta/day, Vega/1%, Rho).
   - Implied volatility solver (bounded bisection).
   - NIFTY 50 & BANKNIFTY skew-calibrated option chain snapshot with OI & PCR(OI).
   - Multi-leg expiry **Payoff Curve** simulator (Short Strangle, Iron Condor, Bull Call Spread).

3. **Market Regime Detector & Alpha Signals (`regime.py`, `signals.py`)**
   - Classifies the Indian market regime (*Low-Vol Bull*, *High-Vol Bull*, *Range-Bound Mean Reversion*, *Risk-Off Defensive*) using trend slope, realized volatility, India VIX, and breadth.
   - Multi-factor composite scoring (Momentum + Trend + Mean Reversion + Quality/Low-Vol) with ATR-based Stop-Loss, Target, R:R ratio, and volatility-sized suggested quantity.

4. **Portfolio Optimizer & Walk-Forward Backtester (`optimizer.py`, `backtest.py`)**
   - Constrained SciPy optimization: *Max Sharpe*, *Risk Parity*, *Min Variance*, *Equal Weight*.
   - No-lookahead weekly-rebalanced backtester with **realistic Indian statutory costs** (STT, NSE exchange txn charge, SEBI fee, Stamp Duty, GST, brokerage, and slippage).

5. **Pluggable Indian Broker Architecture (`backend/app/adapters/`)**
   - Active **Paper Trading Engine** with **semi-automated 1-click confirmation queue** and **`₹10,000 Starter Mode`**.
   - Ready-to-wire adapter metadata for **DhanHQ**, **Angel One SmartAPI**, **Upstox API v2**, **Fyers API v3** (all free), and **Zerodha Kite Connect** (optional paid).

6. **Full Technical Indicators, Patterns & Order Book (`indicators.py`)**
   - 25+ indicators: **EMA (9/21/50/200)**, **SMA (20/50/200)**, **Supertrend**, **ADX/+DI/-DI**, **Ichimoku Cloud**, **RSI(14)**, **MACD(12,26,9)**, **Stochastic %K/%D**, **CCI(20)**, **Williams %R**, **ROC(10)**, **MFI(14)**, **Bollinger Bands + TTM Squeeze**, **ATR%**, **VWAP**, **OBV**, **RVOL**, **Standard & Camarilla Pivots**, **52W S/R**, **Candlestick Patterns**, and **5-Level Market Depth**.

7. **7-Gate High-Conviction Profitability Filter & Exit Triggers (`signals.py`, `exit_triggers.py`)**
   - Filters noisy low-quality setups; promotes only **`A+_TRIGGER`** trades that pass Supertrend, MACD, RSI/Z-score entry zone, ADX/OBV participation, R:R ≥ 2.0x, Market Regime alignment, and positive **Cost-Adjusted Expected Value (EV)** after Indian STT/GST/stamp-duty/slippage.
   - Monitors open holdings for `STOP_LOSS_HIT`, `TARGET_HIT`, `TRAIL_TO_BREAKEVEN`, `TRAIL_STOP_LOCK_PROFIT`, and `SUPERTREND_REVERSAL`.

8. **WhatsApp-First Zero-Cost Alerts (`alerts.py`)**
   - **Priority #1: WhatsApp** via **CallMeBot Free Personal API** OR **Meta WhatsApp Cloud API Free Tier** (plus multi-number support via `WHATSAPP_NUMBERS`), AND **1-click `wa.me` deep links** on every alert & signal even with zero API keys!
   - Backup free channels: **Telegram Bot API**, **Discord Webhook**, **`ntfy.sh`**, and **SQLite `alert_history`**.

---

## ₹0 / Month Zero-Investment Stack

QUANT is engineered to run completely free with zero paid software, APIs, or hosting required:

| Layer | Technology | Cost |
| :--- | :--- | :--- |
| **Backend & Risk Engine** | Python 3.12 + FastAPI + NumPy/Pandas/SciPy | **₹0** (Open Source) |
| **Frontend Terminal** | React 18 + Vite + TypeScript + Recharts | **₹0** (Open Source) |
| **Market Data Feed** | `yfinance` (27 Indian NSE/Index/Gold/Silver/ETF/VIX tickers) + offline fallback | **₹0** |
| **Database / Audit Log** | Built-in SQLite (WAL mode) local file (`data/runtime/quant.db`) | **₹0** |
| **WhatsApp-First Alerts** | CallMeBot free API / Meta Cloud API free tier / 1-click `wa.me` + Telegram/Discord/`ntfy.sh` | **₹0** |
| **Standalone Windows EXE** | Built automatically via free GitHub Actions (`windows-latest` + PyInstaller) | **₹0** |
| **Optional Live Broker API** | DhanHQ / Angel One SmartAPI / Upstox v2 / Fyers v3 (Kite Connect is optional paid) | **₹0** (brokerage/taxes apply only when trading live capital) |

---

## Free WhatsApp Setup (₹0 — Official Sources Only)

> **Privacy note:** CallMeBot is an unofficial hobbyist project whose `+34` bot numbers rotate and occasionally fill up. Always check the current active number directly on CallMeBot's official page — **never** message a hardcoded number from memory or third-party posts.

- **Option A — Official Meta WhatsApp Cloud API (Free Tier, safest for WhatsApp):** Create a free app at [developers.facebook.com](https://developers.facebook.com/) and set `WHATSAPP_NUMBERS`, `META_WA_PHONE_NUMBER_ID`, and `META_WA_ACCESS_TOKEN` in `.env` next to `QUANT.exe`.
- **Option B — CallMeBot (Unofficial Personal Bot, ₹0):** Get the current active bot number from [callmebot.com/blog/free-api-whatsapp-messages](https://www.callmebot.com/blog/free-api-whatsapp-messages/), send `I allow callmebot to send me messages`, then put your key in `.env`:
  ```env
  WHATSAPP_NUMBERS=91XXXXXXXXXX
  CALLMEBOT_API_KEY=your_free_key
  ALERT_ONLY_A_PLUS=true
  ```
- **Option C — Telegram Bot API (₹0 forever, easiest private push):** Create your own private bot via `@BotFather` (no third-party phone numbers or slot limits) and set `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`.

---

## Windows Desktop App (`QUANT.exe` — ₹0)

Every push to `main` automatically builds a standalone **Windows `QUANT.exe`** via **GitHub Actions (free `windows-latest` runner)** — no Python or Node installation needed on your PC:

1. Open the **Actions** tab on GitHub → click the latest **Build Windows EXE** workflow run.
2. Scroll to **Artifacts** and download **`QUANT-Windows-EXE`**.
3. Extract `QUANT.exe` into a folder (e.g. `C:\QUANT\`).
4. Double-click **`QUANT.exe`** to launch!
   - First time, Windows SmartScreen may show *"Windows protected your PC"* because it's an unsigned free personal build → click **More info → Run anyway**.
   - Your SQLite trade history, settings, and alerts persist automatically in `data\runtime\quant.db` right next to `QUANT.exe`.
   - To enable free phone alerts or broker adapters, place a `.env` file (copied from `.env.example`) right next to `QUANT.exe`.

You can also build `QUANT.exe` locally on Windows by running `build_exe.bat`.

---

## Quick Start (Developer Mode)

```bash
# 1. Backend setup
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# 2. Frontend setup
cd frontend && npm install && cd ..

# 3. Run both servers
./run.sh
```

- **Terminal UI:** `http://localhost:5173`
- **FastAPI Docs:** `http://localhost:8000/docs`
- **WebSocket Stream:** `ws://localhost:8000/ws/stream`

---

## Run Tests

```bash
.venv/bin/pytest backend/tests -v
```

---

## Environment Configuration

Copy `.env.example` to `.env` to customize your starting capital (₹), daily loss/drawdown circuit breakers, sector caps, and future live broker API credentials. **Never commit `.env`.**

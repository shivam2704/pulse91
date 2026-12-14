# Pulse91 — Dalal Street Intelligent Quant Terminal & Live Demat Gateway

Pulse91 is a multi-tenant quantitative trading terminal engineered for the Indian Stock Market (NSE & BSE). It combines a 5-Pillar Quant Confluence Engine, NSE IPO & Shareholding Intelligence, AI-assisted trade theses, Personal Watchlist Telegram Alerts, FIFO Trade Analytics, and live multi-broker Demat execution (Groww, DhanHQ, Zerodha Kite, and Angel One).

---

## Architecture Overview

```
                      ┌────────────────────────────────────────────┐
                      │       Pulse91 React 18 Quant Terminal      │
                      │ Lightweight Charts v5 • Recharts • Dark/Light │
                      └─────────────────────┬──────────────────────┘
                                            │ WebSocket / REST (JWT + Guest Isolation)
                                            ▼
                      ┌────────────────────────────────────────────┐
                      │           FastAPI Quant Server             │
                      │ - Scanner Router     - Demat Router        │
                      │ - Trade Router       - Alerts Router       │
                      │ - Watchlist Router   - Background Workers  │
                      └─────────────────────┬──────────────────────┘
                                            │
        ┌───────────────────────────────────┼──────────────────────────────────┐
        ▼                                   ▼                                  ▼
┌───────────────────┐             ┌───────────────────┐             ┌──────────────────────┐
│  Quant & Intel    │             │  Watchlist & Auto │             │  Multi-Tenant Broker │
│ - 5-Pillar Engine │             │ - 5m Pivot/Score  │             │ - Groww (Secret/TOTP)│
│ - NSE IPO Tracker │             │   Telegram Alerts │             │ - DhanHQ / Zerodha   │
│ - Track Record    │             │ - Auto-Trader     │             │ - Angel One SmartAPI │
│ - Corp Risk Guard │             │   (auto_exit=True │             │ - Sandbox (₹10,000)  │
│ - Shareholding    │             │   only on bot buys)│            │ - Fernet Vault (DB)  │
└───────────────────┘             └───────────────────┘             └──────────────────────┘
```

---

## Core Capabilities

1. **5-Pillar Confluence Engine & Monday Track Record**:
   - **Pillar 1 (Market Regime)**: NIFTY 50 trend, 20/50-EMA filter, ADX trend strength, NSE Advance/Decline breadth, and FII/DII net institutional cash flow.
   - **Pillar 2 (Sector Relative Strength)**: Dynamic sector outperformance factor vs NIFTY 50.
   - **Pillar 3 (Minervini VCP & Trend Template)**: Volatility Contraction Pattern contractions, 8-Point Trend Template, and Stockbee Episodic Pivots.
   - **Pillar 4 (Institutional Delivery & Derivatives)**: NSE delivery accumulation and Option Chain Put-Call Ratio (PCR).
   - **Pillar 5 (CANSLIM Fundamental Health)**: YoY PAT growth, ROCE, and Debt/Equity buffer.
   - **Monday Top 15 Track Record**: Snapshots weekly Top 15 picks (ISO-week Monday keyed for NSE holiday resilience) and tracks basket return & alpha vs NIFTY 50.

2. **NSE IPO Tracker (Listed, Open Now & Upcoming)**:
   - **Listed (1Y)**: Evaluates NSE Mainboard (`EQ`) listings from the past year (`30D` / `90D` / `6M` / `1Y`), filtering Strong Contenders (`score ≥ 65`, up to 100 results).
   - **Open Now & Upcoming**: Live NSE primary-market feed with **All / Mainboard / SME** filtering, 5:00 PM IST closing-date cutoff enforcement, and `/api/ipo-detail` enrichment (**QIB / NII / Retail** & FII/DII/MF book).
   - **On-Demand AI IPO Analysis**: 1-hour cached demand & risk breakdown (LLM cascade + Gemini Search Grounding when configured).

3. **Personal Watchlist & Smart Telegram Alerts**:
   - Star/unstar stocks from any scanner table or the Stock Deep-Dive modal into **My Watchlist** (persisted per authenticated `account_id`).
   - Independent 5-minute background worker evaluates starred symbols during NSE market hours (`09:15–15:30 IST`) and dispatches 1-click **Telegram Bot Alerts** on **VCP Pivot Breakouts** or **Confluence ≥ 80** (24h per-trigger cooldown).

4. **FIFO Trade Journal & Portfolio Analytics**:
   - Chronological FIFO matching (`BUY → SELL`) isolated by `(account_id, mode)` across **Sandbox** and **Live Demat**.
   - Displays **Win Rate %**, **Realized P&L**, **Profit Factor**, **Avg Win / Loss**, Cumulative **Equity Curve** (`Recharts`), and excludes unmatched pre-existing Demat sells from Win Rate.

5. **Earnings & Corporate Action Risk Guard**:
   - Pulls upcoming NSE `event-calendar` (**Financial Results** / Board Meetings) and `corporates-corporateActions` (**Dividend / Bonus / Split Ex-Dates**) with a 24h bounded cache.
   - Surfaces non-blocking **Event Risk Guard** warnings inside the Stock Deep-Dive card and 1-Click Order Execution modal before placing trades.

6. **Multi-Broker Gateway & Auto-Trader Safety**:
   - **Groww** (`growwapi` SDK — supports both daily Approval Secret and **TOTP Secret** auto-daily rotation + explicit session-expiry detection), **DhanHQ**, **Zerodha Kite**, **Angel One SmartAPI**, and **₹10,000 Paper Sandbox**.
   - **Auto-Trader Safety Guard**: Surveillance tracks pre-existing Demat holdings with `auto_exit=False` so Auto-Trader never liquidates your existing long-term holdings.

7. **TradingView Candlestick Charts, Shareholding & Dual Theme**:
   - Interactive `lightweight-charts` v5.3.0 with Pivot, Target 1/2, Stop-Loss, 20/50/200-DMA, VWAP, and RSI overlays.
   - Quarterly **Shareholding Pattern** (Promoters, FIIs, DIIs, Public + QoQ delta).
   - **Daylight Light Mode & Night Terminal Dark Mode** toggle in the navbar (persisted in `localStorage`).

---

## Getting Started

### 1. Environment Configuration
Copy `.env.example` to `.env` and configure your keys (`SUPABASE_URL`, `SUPABASE_KEY`, `BROKER_ENCRYPTION_KEY` / `FERNET_KEY`, `TELEGRAM_BOT_TOKEN`, `GROQ_API_KEY`, and optionally `GEMINI_API_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`).

### 2. Core Quant Server
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m uvicorn core.main:app --host 0.0.0.0 --port 8000
```

### 3. Trading Terminal (UI)
```bash
cd terminal
npm install
npm run build # builds to terminal/dist/ served by FastAPI
```

Visit: `http://localhost:8000`

### 4. Tests
```bash
.venv/bin/pytest -q
```

---

## Security & Multi-Tenant Isolation
- **Authentication**: Supabase JWT verification (`auth_service.py`) with 30-minute guest session isolation for read/sandbox flows; Live Broker, Watchlist, and Auto-Trader controls require authenticated sign-in.
- **Credential Vault**: Per-user broker credentials are encrypted at rest with Fernet (`crypto_service.py`) and hydrated into isolated per-`account_id` adapter instances.
- **Database Migrations**: Idempotent SQL migrations under `supabase/migrations/` (`001_initial_schema.sql`, `002_watchlist_trackrecord.sql`) with Row-Level Security policies.
- **Market Hours & Fail-Open Guards**: Order execution respects NSE/BSE hours (`09:15–15:30 IST`), outbound HTTP/LLM calls use explicit timeouts and bounded caches, and CORS origins are restricted via `ALLOWED_ORIGINS` in production.

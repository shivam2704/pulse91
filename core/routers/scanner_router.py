"""
pulse91/backend/routers/scanner_router.py
API endpoints for On-Demand Index Scanning, Monday 8 AM Scan, and Single-Stock Deep Dive
"""

import asyncio
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from ..quant import index_scanner_engine, confluence_engine
from ..services import market_data_engine

router = APIRouter(prefix="/api/v1/scan", tags=["Scanner & Confluence Analysis"])
_SCAN_SEMAPHORE = asyncio.Semaphore(2)
_SCAN_LOCKS: dict[str, asyncio.Lock] = {}


def _get_scan_lock(key: str) -> asyncio.Lock:
    lock = _SCAN_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _SCAN_LOCKS[key] = lock
    return lock

@router.get("/indices")
def get_available_indices():
    """Returns list of available Indian stock indices for on-demand scanning."""
    return {
        "success": True,
        "indices": index_scanner_engine.get_available_indices()
    }

@router.get("/regime")
def get_live_market_regime():
    """
    Returns real-time NSE Market Regime, live NIFTY 50 index price,
    percentage change, market open status, and trend condition.
    """
    return {
        "success": True,
        "market": market_data_engine.get_market_regime()
    }

@router.get("/search")
def search_indices_and_stocks(q: str = Query(..., min_length=1, description="Search query for stocks or indices")):
    """
    Intelligent Search endpoint:
    Searches both indices and individual NSE stocks by symbol, name, or sector.
    """
    clean_q = q.strip().upper()
    clean_q_lower = q.strip().lower()

    # 1. Search Indices
    matching_indices = []
    index_aliases = {
        "SMALLCAP": "NIFTY_SMALLCAP_100",
        "SMALL": "NIFTY_SMALLCAP_100",
        "MIDCAP": "NIFTY_MIDCAP_100",
        "MID": "NIFTY_MIDCAP_100",
        "BANK": "NIFTY_BANK",
        "BANKNIFTY": "NIFTY_BANK",
        "AUTO": "NIFTY_AUTO",
        "IT": "NIFTY_IT",
        "TECH": "NIFTY_IT",
        "PHARMA": "NIFTY_PHARMA",
        "HEALTH": "NIFTY_PHARMA",
        "METAL": "NIFTY_METAL",
        "STEEL": "NIFTY_METAL",
        "FMCG": "NIFTY_FMCG",
        "NIFTY50": "NIFTY_50",
        "NEXT50": "NIFTY_NEXT_50",
    }

    alias_target = index_aliases.get(clean_q)

    for k, v in market_data_engine.indices.items():
        is_match = (
            clean_q in k or
            clean_q_lower in v["name"].lower() or
            clean_q_lower in v["description"].lower() or
            k == alias_target
        )
        if is_match:
            matching_indices.append({
                "type": "INDEX",
                "key": k,
                "name": v["name"],
                "description": v["description"],
                "count": len(v["symbols"])
            })

    # 2. Search Stocks
    matching_stocks = []
    seen_syms = set()

    for sym, meta in market_data_engine.stock_meta.items():
        if (
            clean_q in sym or
            clean_q_lower in meta["name"].lower() or
            clean_q_lower in meta["sector"].lower()
        ):
            seen_syms.add(sym)
            matching_stocks.append({
                "type": "STOCK",
                "symbol": sym,
                "name": meta["name"],
                "sector": meta["sector"],
                "ltp": market_data_engine._price_cache.get(sym)
            })

    for idx_data in market_data_engine.indices.values():
        for sym in idx_data["symbols"]:
            if sym not in seen_syms and clean_q in sym:
                seen_syms.add(sym)
                matching_stocks.append({
                    "type": "STOCK",
                    "symbol": sym,
                    "name": f"{sym} Ltd",
                    "sector": "Diversified",
                    "ltp": None
                })

    # 3. Search full NSE EQUITY_L.csv master (2,000+ Mainboard stocks by Symbol OR Company Name, e.g. "Ather Energy")
    try:
        from ..services.ipo_service import ipo_tracker_service
        all_nse = ipo_tracker_service.fetch_recent_listings(days=36500)
        for item in all_nse:
            sym = item.get("symbol") or ""
            cname = item.get("company_name") or ""
            if not sym or sym in seen_syms:
                continue
            if clean_q in sym or clean_q_lower in cname.lower():
                seen_syms.add(sym)
                matching_stocks.append({
                    "type": "STOCK",
                    "symbol": sym,
                    "name": cname or f"{sym} Ltd",
                    "sector": "NSE Equity",
                    "ltp": None
                })
                if len(matching_stocks) >= 24:
                    break
    except Exception:
        pass

    matching_stocks.sort(key=lambda s: (0 if s["symbol"] == clean_q else (1 if s["symbol"].startswith(clean_q) else 2)))
    top_stocks = matching_stocks[:8]
    for st in top_stocks:
        if st.get("ltp") is None:
            st["ltp"] = market_data_engine._price_cache.get(st["symbol"])

    return {
        "success": True,
        "query": q,
        "indices": matching_indices[:4],
        "stocks": top_stocks
    }

@router.get("/index")
async def scan_index_on_demand(
    index_key: str = Query("NIFTY_50", description="Index key, e.g. NIFTY_50, NIFTY_BANK, NIFTY_IT"),
    limit: Optional[int] = Query(None, description="Optional limit to return only Top N stocks (e.g. limit=15)"),
    refresh: bool = False,
):
    """
    On-Demand Index Scanner: Scans all constituent stocks in the requested index,
    computes 5-Pillar Confluence Scores, and returns ranked opportunities.
    Cached per trading day in RAM + Supabase unless refresh=True.
    """
    try:
        async with _get_scan_lock(f"index:{index_key.upper()}"):
            async with _SCAN_SEMAPHORE:
                data = await asyncio.to_thread(
                    index_scanner_engine.scan_index, index_key, limit=limit, force_refresh=refresh
                )
        return {"success": True, **data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/monday-top15")
async def get_monday_weekly_top15(refresh: bool = False):
    """
    Monday 08:00 AM Master Weekly Scan:
    Returns the Top 15 highest-confluence stock setups for the trading week.
    """
    try:
        async with _get_scan_lock("monday-top15"):
            async with _SCAN_SEMAPHORE:
                data = await asyncio.to_thread(
                    index_scanner_engine.run_monday_8am_scan, force_refresh=refresh
                )
        return {"success": True, **data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/monday-track-record")
def get_monday_track_record(weeks: int = Query(8, ge=1, le=26)):
    """
    Returns historical Monday Top 15 weekly snapshots evaluated against live LTP & NIFTY 50 alpha.
    """
    from ..services.track_record_service import track_record_service
    data = track_record_service.get_track_record(weeks=weeks)
    return {"success": True, **data}

@router.get("/ipos")
async def get_recent_ipos(
    days: int = Query(365, ge=7, le=365, description="Lookback window in days (max 365)"),
    limit: int = Query(100, ge=5, le=150, description="Max recent IPOs to evaluate"),
    refresh: bool = False
):
    """
    Recent NSE IPOs (up to last 1 year from today):
    Always non-blocking: returns cached weekly 1Y evaluation sliced by `days`,
    and triggers a background scan when `refresh=True` or a new Monday week begins.
    """
    try:
        from ..services.ipo_service import ipo_tracker_service
        data = ipo_tracker_service.get_recent_ipos_snapshot(days=days, limit=limit, force_refresh=refresh)
        return {"success": True, **data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"IPO scan failed: {str(e)}")

@router.get("/ipos/live")
def get_open_and_upcoming_ipos(refresh: bool = False):
    """
    Fetches live Open and Upcoming IPOs from NSE (15m Open / 24h Upcoming cache with graceful fallback).
    """
    from ..services.ipo_service import ipo_tracker_service
    data = ipo_tracker_service.fetch_open_and_upcoming_ipos(force_refresh=refresh)
    return {"success": True, **data}


class OpenIpoAnalyzeRequest(BaseModel):
    symbol: Optional[str] = None
    company_name: str
    refresh: bool = False


@router.post("/ipos/analyze")
def analyze_open_ipo(req: OpenIpoAnalyzeRequest):
    """
    Generates an institutional demand & risk analysis for a currently OPEN NSE IPO
    using server-verified live NSE subscription & issue telemetry.
    """
    from ..services.ipo_service import ipo_tracker_service
    from ..services import llm_service

    live_data = ipo_tracker_service.fetch_open_and_upcoming_ipos(force_refresh=False)
    open_list = live_data.get("open") or []
    target_sym = (req.symbol or "").strip().upper()
    target_name = req.company_name.strip().upper()

    matched = next(
        (
            item for item in open_list
            if (target_sym and (item.get("symbol") or "").upper() == target_sym)
            or (item.get("company_name") or "").strip().upper() == target_name
        ),
        None,
    )
    if not matched:
        raise HTTPException(status_code=404, detail="Open IPO not found in live NSE schedule.")

    analysis = llm_service.analyze_open_ipo(matched, force_refresh=req.refresh)
    return {"success": True, **analysis}

@router.get("/stock/{symbol}")
def evaluate_single_stock(symbol: str):
    """
    Deep-dive 5-Pillar evaluation on any specific NSE/BSE stock ticker.
    """
    try:
        evaluation = confluence_engine.evaluate_stock(symbol)
        try:
            from ..services.ipo_service import ipo_tracker_service
            ipo_tracker_service.patch_cached_symbol(evaluation)
        except Exception:
            pass
        return {"success": True, "data": evaluation}
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Stock evaluation failed: {str(e)}")

@router.get("/candles/{symbol}")
def get_stock_candles(symbol: str, timeframe: str = "D", count: Optional[int] = None):
    """
    Retrieves OHLCV candle data for TradingView candlestick charts.
    Default: Daily = 250 bars (1 Year), Weekly = 104 bars (2 Years), Hourly = 120 bars.
    """
    try:
        actual_count = count if count is not None and count > 0 else 0
        candles = market_data_engine.generate_candles(symbol, timeframe, actual_count)
        return {"success": True, "symbol": symbol.upper(), "timeframe": timeframe, "candles": candles}
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/shareholding/{symbol}")
def get_stock_shareholding(symbol: str):
    """
    Returns latest quarterly shareholding pattern (Promoters, FIIs, DIIs, Public) for an NSE stock.
    """
    try:
        data = market_data_engine.get_shareholding_pattern(symbol)
        return {"success": True, **data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Shareholding lookup failed: {str(e)}")


@router.get("/events/{symbol}")
def get_stock_corporate_events(symbol: str):
    """
    Returns upcoming NSE Financial Results & Corporate Actions (Ex-Dates) within 30 days.
    Fail-open: returns empty events list if NSE is unavailable.
    """
    data = market_data_engine.get_corporate_events(symbol)
    return {"success": True, **data}

@router.get("/explain/{symbol}")
def explain_stock_confluence(symbol: str, refresh: bool = False):
    """
    Generates an AI Buy-vs-Wait Quant Thesis strictly from public 5-pillar telemetry.
    Never accesses or sends user Demat funds, holdings, or orders.
    """
    try:
        from ..services import llm_service
        evaluation = confluence_engine.evaluate_stock(symbol)
        news_sentiment = market_data_engine.get_stock_news_sentiment(symbol)
        explanation = llm_service.explain_stock_setup(
            evaluation, force_refresh=refresh, news_sentiment=news_sentiment
        )
        return {"success": True, "news_sentiment": news_sentiment, **explanation}
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"AI analysis failed: {str(e)}")

@router.get("/market-brief")
def get_ai_market_brief(refresh: bool = False):
    """
    Generates a daily cached Dalal Street AI Market Pulse brief from public NIFTY regime,
    FII/DII institutional flows, and Monday Top 15 sector leadership.
    """
    try:
        from ..services import llm_service
        regime = market_data_engine.get_market_regime()
        monday_data = index_scanner_engine.run_monday_8am_scan(force_refresh=False)
        top_sectors = monday_data.get("top_outperforming_sectors", [])
        top_picks = monday_data.get("picks", [])
        brief = llm_service.generate_market_brief(regime, top_sectors, top_picks, force_refresh=refresh)
        return {"success": True, **brief}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Market brief failed: {str(e)}")

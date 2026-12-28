"""
pulse91/backend/engines/market_data.py
NSE/BSE Market Data, Indices Universe, and Multi-Timeframe Price & Delivery Analytics
"""

import math
import time
import datetime
import json
import csv
import io
import logging
import threading
from collections import OrderedDict
import httpx
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any, Optional

logger = logging.getLogger("market_data")

def is_nse_market_open() -> bool:
    """
    Checks if NSE/BSE cash equity market is currently in an active trading session:
    Monday through Friday, 09:15 AM to 03:30 PM IST (Asia/Kolkata).
    """
    now = datetime.datetime.now(ZoneInfo("Asia/Kolkata"))
    
    # Check weekend (Saturday = 5, Sunday = 6)
    if now.weekday() >= 5:
        return False
        
    start_time = datetime.time(9, 15)
    end_time = datetime.time(15, 30)
    current_time = now.time()
    
    return start_time <= current_time <= end_time

# Official NSE Index definitions — constituent symbols are restored from Supabase
# (`nse_indices_backup`) and synced live daily from nsearchives.nseindia.com.
NSE_INDICES: Dict[str, Dict[str, Any]] = {
    "NIFTY_50": {
        "name": "Nifty 50",
        "description": "Top 50 Mega-Cap Companies listed on NSE",
        "benchmark": True,
        "symbols": [],
    },
    "NIFTY_NEXT_50": {
        "name": "Nifty Next 50",
        "description": "50 Large-Cap Companies next in line after Nifty 50",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_MIDCAP_100": {
        "name": "Nifty Midcap 100",
        "description": "Top 100 high-growth mid-cap market leaders",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_BANK": {
        "name": "Nifty Bank",
        "description": "Most Liquid Banking Giants",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_IT": {
        "name": "Nifty IT",
        "description": "Indian Information Technology & Software Leaders",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_AUTO": {
        "name": "Nifty Auto",
        "description": "Automotive OEMs, 2-Wheelers, EVs and Component Makers",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_PHARMA": {
        "name": "Nifty Pharma",
        "description": "Pharmaceuticals, Biopharmaceuticals & Healthcare",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_METAL": {
        "name": "Nifty Metal",
        "description": "Steel, Aluminium, Copper, Zinc & Mining Leaders",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_FMCG": {
        "name": "Nifty FMCG",
        "description": "Fast Moving Consumer Goods & Defensive Leaders",
        "benchmark": False,
        "symbols": [],
    },
    "NIFTY_SMALLCAP_100": {
        "name": "Nifty Smallcap 100",
        "description": "High-Beta Small-Cap Growth & Outperformance Universe",
        "benchmark": False,
        "symbols": [],
    },
}

# Runtime stock metadata cache populated dynamically from live NSE CSVs,
# NSE EQUITY_L.csv master, and live Screener.in fundamentals.
STOCK_METADATA: Dict[str, Dict[str, Any]] = {}

class MarketDataEngine:
    """
    Manages live indices, synthetic/live tick feeds, multi-timeframe candles,
    and NSE Bhavcopy delivery metrics.
    """
    def __init__(self):
        self.indices = NSE_INDICES
        self.stock_meta = STOCK_METADATA
        self._indices_synced_at: float = 0.0
        self._cache_lock = threading.RLock()
        self._regime_lock = threading.Lock()
        self._http_client = httpx.Client(
            timeout=5.0,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        self._price_cache: OrderedDict[str, float] = OrderedDict()
        self._price_timestamp_cache: Dict[str, float] = {}
        self._nifty_cache: Dict[str, Any] = {"data": None, "timestamp": 0}
        self._index_quote_cache: Dict[str, Dict[str, Any]] = {}
        self._nifty_candle_cache: Dict[str, Dict[str, Any]] = {}
        self._stock_candle_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._fii_dii_cache: Dict[str, Any] = {"data": None, "timestamp": 0}
        self._breadth_cache: Dict[str, Any] = {"data": None, "timestamp": 0}
        self._feed_consecutive_failures: int = 0
        self._feed_circuit_open_until: float = 0.0
        self._load_indices_db_backup()
        self._init_live_prices()

    def is_circuit_open(self) -> bool:
        return time.time() < self._feed_circuit_open_until

    def _record_feed_success(self) -> None:
        self._feed_consecutive_failures = 0
        self._feed_circuit_open_until = 0.0

    def _record_feed_failure(self) -> None:
        self._feed_consecutive_failures += 1
        if self._feed_consecutive_failures >= 3:
            self._feed_circuit_open_until = time.time() + 60.0

    def _load_indices_db_backup(self) -> None:
        """Restores last verified NSE index constituent lists from Supabase backup."""
        try:
            from .supabase_service import supabase_service
            backup = supabase_service.get_market_cache("nse_indices_backup")
            if isinstance(backup, dict):
                for key, syms in backup.items():
                    if key in self.indices and isinstance(syms, list) and syms:
                        self.indices[key]["symbols"] = syms
        except Exception:
            pass

    def _fetch_yahoo_index_quote(
        self,
        yahoo_symbol: str,
        fallback: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Fetches official real-time or EOD closing index quote from Yahoo Finance
        with intelligent caching (60s during trading hours, 10m when closed).
        """
        now = time.time()
        market_open = is_nse_market_open()
        cache_duration = 60.0 if market_open else 600.0

        cached = self._index_quote_cache.get(yahoo_symbol)
        if cached and cached.get("data") and (now - cached.get("timestamp", 0) < cache_duration):
            return cached["data"]

        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}?interval=1d&range=1d"
            resp = self._http_client.get(url, timeout=3.5)
            resp.raise_for_status()
            data = resp.json()
            meta = data["chart"]["result"][0]["meta"]
            ltp = float(meta.get("regularMarketPrice"))

            official_pct = meta.get("regularMarketChangePercent")
            if official_pct is not None:
                change_pct = round(float(official_pct), 2)
            else:
                prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or ltp)
                change_pct = round(((ltp - prev_close) / max(1.0, prev_close)) * 100, 2)

            res = {
                "ltp": round(ltp, 2),
                "previous_close": float(meta.get("chartPreviousClose") or meta.get("previousClose") or ltp),
                "change_pct": change_pct,
            }
            self._index_quote_cache[yahoo_symbol] = {"data": res, "timestamp": now}
            return res
        except Exception as e:
            logger.debug(f"Live index quote fetch notice ({yahoo_symbol}): {e}")
            if cached and cached.get("data"):
                return cached["data"]
            return fallback or {"ltp": None, "previous_close": None, "change_pct": None}

    def _fetch_real_nifty(self) -> Dict[str, Any]:
        """
        Fetches official real-time or EOD closing NIFTY 50 settlement data
        from exchange feeds with intelligent caching (60s during trading hours, 10m when closed).
        """
        return self._fetch_yahoo_index_quote("%5ENSEI")

    def _fetch_real_sensex(self) -> Dict[str, Any]:
        """Fetches official real-time or EOD closing BSE SENSEX quote."""
        return self._fetch_yahoo_index_quote("%5EBSESN")

    def _fetch_real_vix(self) -> Dict[str, Any]:
        """Fetches official real-time or EOD closing India VIX quote."""
        return self._fetch_yahoo_index_quote("%5EINDIAVIX")

    def _init_live_prices(self):
        # Set dynamic initial live prices
        for sym, meta in self.stock_meta.items():
            self._price_cache[sym] = meta["base_price"]

    def _fetch_real_fii_dii(self) -> Dict[str, Any]:
        """
        Fetches official provisional daily FII/FPI and DII net investment flow
        directly from the NSE India exchange feed with intelligent caching.
        """
        now = time.time()
        market_open = is_nse_market_open()
        cache_duration = 120.0 if market_open else 1800.0

        if self._fii_dii_cache.get("data") and (now - self._fii_dii_cache.get("timestamp", 0) < cache_duration):
            return self._fii_dii_cache["data"]

        try:
            url = "https://www.nseindia.com/api/fiidiiTradeReact"
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Accept": "application/json",
                "Referer": "https://www.nseindia.com/reports/fii-dii",
            }
            with httpx.Client(headers=headers, timeout=5.0, follow_redirects=True) as client:
                client.get("https://www.nseindia.com")
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()
            dii_net = 0.0
            fii_net = 0.0
            date_str = ""
            for item in data:
                cat = item.get("category", "")
                net_val = float(str(item.get("netValue", 0.0)).replace(",", ""))
                date_str = item.get("date", date_str)
                if "DII" in cat:
                    dii_net = net_val
                elif "FII" in cat or "FPI" in cat:
                    fii_net = net_val
            total_net = round(dii_net + fii_net, 2)
            res = {
                "total_net_cr": total_net,
                "fii_net_cr": fii_net,
                "dii_net_cr": dii_net,
                "date": date_str
            }
            self._fii_dii_cache = {"data": res, "timestamp": now}
            return res
        except Exception as e:
            logger.debug(f"Live FII/DII fetch notice: {e}")
            if self._fii_dii_cache.get("data"):
                return self._fii_dii_cache["data"]
            return {
                "total_net_cr": None,
                "fii_net_cr": None,
                "dii_net_cr": None,
                "date": None,
            }

    def _fetch_stock_live_price(self, symbol: str) -> Optional[float]:
        """
        Fetches official real-time or EOD settlement price for any NSE equity symbol.
        Uses a 3-failure / 60s circuit breaker so upstream outages degrade cleanly to cache.
        """
        if self.is_circuit_open():
            return None
        sym = symbol.upper().replace(".NS", "").replace(" ", "")
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}.NS?interval=1d&range=1d"
            resp = self._http_client.get(url, timeout=3.0)
            if resp.status_code == 200:
                data = resp.json()
                meta = data["chart"]["result"][0]["meta"]
                ltp = float(meta.get("regularMarketPrice", 0))
                if ltp > 0 and math.isfinite(ltp):
                    self._record_feed_success()
                    return round(ltp, 2)
            self._record_feed_failure()
        except Exception:
            self._record_feed_failure()
        return None

    @staticmethod
    def _normalize_nse_symbol(symbol: str) -> str:
        """Strips broker/feed suffixes (-EQ, -BE, -BZ, .NS, .BO) for canonical NSE symbol lookup."""
        sym = str(symbol or "").strip().upper()
        for ext in (".NS", ".BO"):
            if sym.endswith(ext):
                sym = sym[: -len(ext)]
        for ser in ("-EQ", "-BE", "-BZ", "-SM", "-ST"):
            if sym.endswith(ser):
                sym = sym[: -len(ser)]
        return sym.strip()

    def get_live_price(self, symbol: str, fallback_price: Optional[float] = None) -> float:
        sym = self._normalize_nse_symbol(symbol)
        if sym in ["NIFTY_50", "NIFTY50", "NIFTY", "^NSEI"]:
            return self._fetch_real_nifty().get("ltp") or 0.0
        if sym in ["SENSEX", "BSESN", "^BSESN"]:
            return self._fetch_real_sensex()["ltp"] or 0.0
        if sym in ["INDIA_VIX", "INDIAVIX", "VIX", "^INDIAVIX"]:
            return self._fetch_real_vix()["ltp"] or 0.0

        now = time.time()
        with self._cache_lock:
            cached = self._price_cache.get(sym)
            cache_time = self._price_timestamp_cache.get(sym, 0)
        cache_duration = 60.0 if is_nse_market_open() else 600.0

        if cached is None or (now - cache_time > cache_duration):
            live_p = self._fetch_stock_live_price(sym)
            if live_p is not None and live_p > 0:
                with self._cache_lock:
                    if len(self._price_cache) >= 500 and sym not in self._price_cache:
                        old_sym, _ = self._price_cache.popitem(last=False)
                        self._price_timestamp_cache.pop(old_sym, None)
                    self._price_cache[sym] = live_p
                    self._price_cache.move_to_end(sym)
                    self._price_timestamp_cache[sym] = now
                    cached = live_p

        meta = self.stock_meta.get(sym)
        if cached is not None and cached > 0:
            return round(cached, 2)
        if meta and (meta.get("base_price") or 0) > 0:
            return round(float(meta["base_price"]), 2)
        if fallback_price is not None and fallback_price > 0:
            return round(float(fallback_price), 2)
        return 0.0

    def sync_live_indices(self, force: bool = False) -> bool:
        """
        Syncs official constituent lists (and real Company Name + Industry) for all 10 NSE indices
        from nsearchives.nseindia.com/content/indices/ once every 24h, backing up to Supabase `settings`.
        """
        now = time.time()
        if not force and self._indices_synced_at and (now - self._indices_synced_at) < 86400:
            return True

        csv_urls = {
            "NIFTY_50": "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
            "NIFTY_NEXT_50": "https://nsearchives.nseindia.com/content/indices/ind_niftynext50list.csv",
            "NIFTY_MIDCAP_100": "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap100list.csv",
            "NIFTY_SMALLCAP_100": "https://nsearchives.nseindia.com/content/indices/ind_niftysmallcap100list.csv",
            "NIFTY_BANK": "https://nsearchives.nseindia.com/content/indices/ind_niftybanklist.csv",
            "NIFTY_IT": "https://nsearchives.nseindia.com/content/indices/ind_niftyitlist.csv",
            "NIFTY_AUTO": "https://nsearchives.nseindia.com/content/indices/ind_niftyautolist.csv",
            "NIFTY_PHARMA": "https://nsearchives.nseindia.com/content/indices/ind_niftypharmalist.csv",
            "NIFTY_METAL": "https://nsearchives.nseindia.com/content/indices/ind_niftymetallist.csv",
            "NIFTY_FMCG": "https://nsearchives.nseindia.com/content/indices/ind_niftyfmcglist.csv",
        }

        def _fetch_one(item):
            key, url = item
            try:
                resp = self._http_client.get(url, timeout=5.0)
                resp.raise_for_status()
                text = resp.text
                rows = list(csv.DictReader(io.StringIO(text)))
                syms: List[str] = []
                meta_updates: Dict[str, Dict[str, Any]] = {}
                for row in rows:
                    sym = (row.get("Symbol") or "").strip().upper()
                    if not sym:
                        continue
                    syms.append(sym)
                    cname = (row.get("Company Name") or "").strip()
                    industry = (row.get("Industry") or "").strip()
                    meta_updates[sym] = {"name": cname or f"{sym} Ltd", "sector": industry or "NSE Equity"}
                return key, syms, meta_updates
            except Exception as e:
                logger.debug(f"NSE index CSV sync skip for {key}: {e}")
                return key, [], {}

        updated = 0
        with ThreadPoolExecutor(max_workers=5) as pool:
            for key, syms, meta_updates in pool.map(_fetch_one, csv_urls.items()):
                if syms and key in self.indices:
                    self.indices[key]["symbols"] = syms
                    updated += 1
                    for sym, info in meta_updates.items():
                        if sym not in self.stock_meta and len(self.stock_meta) < 5000:
                            self.stock_meta[sym] = {
                                "name": info["name"],
                                "sector": info["sector"],
                                "base_price": 0.0,
                                "pe": None,
                                "roce": None,
                                "debt_eq": None,
                                "pat_growth": None,
                            }
                        elif sym in self.stock_meta and self.stock_meta[sym].get("sector") in ("Diversified", "NSE Equity"):
                            self.stock_meta[sym]["sector"] = info["sector"]
                            if info["name"]:
                                self.stock_meta[sym]["name"] = info["name"]
        if updated > 0:
            self._indices_synced_at = now
            try:
                from .supabase_service import supabase_service
                if supabase_service.is_active:
                    supabase_service.set_market_cache(
                        "nse_indices_backup",
                        {k: v["symbols"] for k, v in self.indices.items()},
                    )
            except Exception:
                pass
        return updated > 0

    def get_index_constituents(self, index_name: str) -> List[str]:
        if not self._indices_synced_at or (time.time() - self._indices_synced_at) >= 86400:
            self.sync_live_indices()
        clean_name = index_name.upper().replace(" ", "_")
        if clean_name in self.indices:
            return self.indices[clean_name]["symbols"]
        # Default to Nifty 50 if unknown
        return self.indices["NIFTY_50"]["symbols"]

    def _fetch_real_market_breadth(self) -> Dict[str, Any]:
        """
        Fetches official real-time Advance/Decline breadth ratio directly from NSE exchange feed.
        """
        now = time.time()
        cache_duration = 60.0 if is_nse_market_open() else 600.0

        if self._breadth_cache.get("data") and (now - self._breadth_cache.get("timestamp", 0) < cache_duration):
            return self._breadth_cache["data"]

        try:
            import httpx
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Accept": "application/json",
                "Referer": "https://www.nseindia.com/market-data/live-equity-market",
            }
            with httpx.Client(headers=headers, timeout=4.0, follow_redirects=True) as client:
                client.get("https://www.nseindia.com")
                r = client.get("https://www.nseindia.com/api/allIndices")
                if r.status_code == 200:
                    data = r.json()
                    for idx in data.get("data", []):
                        if idx.get("index") == "NIFTY 50":
                            adv = int(idx.get("advances", 0))
                            dec = int(idx.get("declines", 0))
                            ratio = round(adv / max(1, dec), 2)
                            res = {"advances": adv, "declines": dec, "ratio": ratio}
                            self._breadth_cache = {"data": res, "timestamp": now}
                            return res
        except Exception as e:
            logger.debug(f"Live market breadth notice: {e}")
            if self._breadth_cache.get("data"):
                return self._breadth_cache["data"]

        return {"advances": 0, "declines": 0, "ratio": None}

    def _calc_nifty_adx(self, candles: List[Dict[str, Any]], period: int = 14) -> Optional[float]:
        """
        Calculates mathematical 14-period ADX (Average Directional Index) directly from real candles.
        Returns None if insufficient bars instead of fabricating a placeholder reading.
        """
        if len(candles) < period * 2:
            return None
        highs = [c["high"] for c in candles]
        lows = [c["low"] for c in candles]
        closes = [c["close"] for c in candles]

        trs, plus_dms, minus_dms = [], [], []
        for i in range(1, len(candles)):
            h, l = highs[i], lows[i]
            prev_h, prev_l, prev_c = highs[i - 1], lows[i - 1], closes[i - 1]
            tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
            trs.append(tr)
            up_move = h - prev_h
            down_move = prev_l - l
            plus_dms.append(up_move if up_move > down_move and up_move > 0 else 0.0)
            minus_dms.append(down_move if down_move > up_move and down_move > 0 else 0.0)

        dxs = []
        for i in range(period, len(trs)):
            tr_sum = sum(trs[i - period : i])
            plus_sum = sum(plus_dms[i - period : i])
            minus_sum = sum(minus_dms[i - period : i])
            plus_di = (plus_sum / max(1.0, tr_sum)) * 100.0
            minus_di = (minus_sum / max(1.0, tr_sum)) * 100.0
            diff = abs(plus_di - minus_di)
            total = plus_di + minus_di
            dxs.append((diff / max(1.0, total)) * 100.0)

        adx = sum(dxs[-period:]) / float(period)
        return round(adx, 1)

    def get_market_regime(self) -> Dict[str, Any]:
        """
        Pillar 1: Market Regime calculation on NIFTY 50
        Checks real 20 EMA, 50 EMA, mathematical ADX, and NSE Advance/Decline breadth.
        Strictly respects NSE market hours (09:15 to 15:30 IST).
        """
        with self._regime_lock:
            return self._get_market_regime_locked()

    def _get_market_regime_locked(self) -> Dict[str, Any]:
        market_open = is_nse_market_open()
        real_nifty = self._fetch_real_nifty()
        real_sensex = self._fetch_real_sensex()
        real_vix = self._fetch_real_vix()
        nifty_ltp = real_nifty.get("ltp")
        nifty_change_pct = real_nifty.get("change_pct")

        # Fetch real Nifty candles to compute authentic EMAs, ADX, and multi-horizon benchmark returns
        nifty_candles = self.generate_candles("NIFTY_50", "D")
        if nifty_candles:
            latest = nifty_candles[-1]
            nifty_20_ema = latest.get("ema20") if latest.get("ema20") is not None else latest.get("ma20")
            nifty_50_ema = latest.get("ema50") if latest.get("ema50") is not None else latest.get("ma50")
            nifty_adx = self._calc_nifty_adx(nifty_candles)
            n_closes = [c["close"] for c in nifty_candles]
            nifty_ret_63d = round(((n_closes[-1] - n_closes[-63]) / n_closes[-63]) * 100, 2) if len(n_closes) >= 63 and n_closes[-63] > 0 else 0.0
            nifty_ret_126d = round(((n_closes[-1] - n_closes[-126]) / n_closes[-126]) * 100, 2) if len(n_closes) >= 126 and n_closes[-126] > 0 else 0.0
            nifty_ret_189d = round(((n_closes[-1] - n_closes[-189]) / n_closes[-189]) * 100, 2) if len(n_closes) >= 189 and n_closes[-189] > 0 else nifty_ret_126d
            nifty_ret_252d = round(((n_closes[-1] - n_closes[-252]) / n_closes[-252]) * 100, 2) if len(n_closes) >= 252 and n_closes[-252] > 0 else nifty_ret_189d
        else:
            nifty_20_ema = None
            nifty_50_ema = None
            nifty_adx = None
            nifty_ret_63d = 0.0
            nifty_ret_126d = 0.0
            nifty_ret_189d = 0.0
            nifty_ret_252d = 0.0

        # When market is closed, freeze strictly at official EOD settlement price!
        if market_open:
            session_status = "NSE/BSE LIVE"
        else:
            session_status = "MARKET CLOSED (EOD SETTLEMENT)"

        is_bullish = bool(nifty_ltp and nifty_50_ema and nifty_adx is not None and nifty_ltp > nifty_50_ema and nifty_adx > 18.0)
        regime_status = "BULLISH_TRENDING" if is_bullish else "CONSOLIDATING"
        regime_score = 19 if is_bullish else 10 # out of 20

        fii_dii = self._fetch_real_fii_dii()
        fii_dii_net = fii_dii.get("total_net_cr")

        breadth = self._fetch_real_market_breadth()
        advance_decline_ratio = breadth.get("ratio")

        return {
            "nifty_ltp": nifty_ltp,
            "nifty_change_pct": nifty_change_pct,
            "sensex_ltp": real_sensex.get("ltp"),
            "sensex_change_pct": real_sensex.get("change_pct"),
            "india_vix": real_vix.get("ltp"),
            "india_vix_change_pct": real_vix.get("change_pct"),
            "nifty_20_ema": nifty_20_ema,
            "nifty_50_ema": nifty_50_ema,
            "adx_14": nifty_adx,
            "nifty_ret_63d": nifty_ret_63d,
            "nifty_ret_126d": nifty_ret_126d,
            "nifty_ret_189d": nifty_ret_189d,
            "nifty_ret_252d": nifty_ret_252d,
            "regime_status": regime_status,
            "is_market_bullish": is_bullish,
            "regime_score": regime_score, # 0-20
            "advance_decline_ratio": advance_decline_ratio,
            "advances": breadth.get("advances", 22),
            "declines": breadth.get("declines", 28),
            "fii_dii_net_flow_cr": fii_dii_net, # Crores INR
            "fii_cr": fii_dii.get("fii_net_cr"),
            "dii_cr": fii_dii.get("dii_net_cr"),
            "fii_dii_date": fii_dii.get("date"),
            "is_market_open": market_open,
            "session_status": session_status,
            "trading_hours": "09:15 - 15:30 IST"
        }

    def _fetch_stock_candles(self, symbol: str, timeframe: str = "D") -> Optional[List[Dict[str, Any]]]:
        """
        Fetches official historical OHLCV candlestick data for any NSE stock or index
        directly from exchange feeds with caching.
        """
        sym = symbol.upper().replace(".NS", "").replace(" ", "")
        cache_key = f"{sym}_{timeframe}"
        now = time.time()
        market_open = is_nse_market_open()
        if market_open:
            cache_duration = 15.0 if timeframe in ("1m", "3m", "5m") else 60.0
        else:
            cache_duration = 1800.0

        with self._cache_lock:
            cached = self._stock_candle_cache.get(cache_key)
            if cached and (now - cached.get("timestamp", 0) < cache_duration):
                self._stock_candle_cache.move_to_end(cache_key)
                return cached.get("candles")

        tf_map = {
            "1m": ("1m", "5d"),
            "3m": ("1m", "5d"),   # Aggregated into 3-minute OHLCV buckets
            "5m": ("5m", "1mo"),
            "15m": ("15m", "1mo"),
            "1H": ("1h", "3mo"),
            "D": ("1d", "2y"),
            "W": ("1wk", "5y")
        }
        interval, range_ = tf_map.get(timeframe, ("1d", "2y"))

        # Map Index vs Stock ticker symbol format
        if sym in ["NIFTY_50", "NIFTY50", "NIFTY", "^NSEI"]:
            target_symbol = "%5ENSEI"
        elif sym in ["NIFTY_BANK", "BANKNIFTY", "NIFTYBANK"]:
            target_symbol = "%5ENSEBANK"
        elif sym in ["NIFTY_IT", "NIFTYIT"]:
            target_symbol = "%5ECNXIT"
        elif sym in ["NIFTY_AUTO"]:
            target_symbol = "%5ECNXAUTO"
        elif sym in ["SENSEX", "BSESN", "^BSESN"]:
            target_symbol = "%5EBSESN"
        elif sym in ["INDIA_VIX", "INDIAVIX", "VIX", "^INDIAVIX"]:
            target_symbol = "%5EINDIAVIX"
        else:
            target_symbol = f"{sym}.NS"

        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{target_symbol}?interval={interval}&range={range_}"
            resp = self._http_client.get(url, timeout=4.0)
            resp.raise_for_status()
            data = resp.json()
            result = data["chart"]["result"][0]
            timestamps = result.get("timestamp", [])
            indicators = result.get("indicators", {}).get("quote", [{}])[0]
            opens = indicators.get("open") or []
            highs = indicators.get("high") or []
            lows = indicators.get("low") or []
            closes_raw = indicators.get("close") or []
            vols = indicators.get("volume") or []
            candles = []
            for i, t in enumerate(timestamps):
                if i >= len(opens) or i >= len(highs) or i >= len(lows) or i >= len(closes_raw):
                    break
                o, h, l, c = opens[i], highs[i], lows[i], closes_raw[i]
                v = (vols[i] if i < len(vols) else 0) or 0
                if None in (o, h, l, c):
                    continue
                fo, fh, fl, fc = float(o), float(h), float(l), float(c)
                if not (math.isfinite(fo) and math.isfinite(fh) and math.isfinite(fl) and math.isfinite(fc)):
                    continue
                candles.append({
                    "time": t,
                    "open": round(fo, 2),
                    "high": round(fh, 2),
                    "low": round(fl, 2),
                    "close": round(fc, 2),
                    "volume": int(v)
                })

            if not candles:
                return None

            # Resample 1m bars into 3m OHLCV buckets if 3m timeframe requested
            if timeframe == "3m":
                buckets: Dict[int, Dict[str, Any]] = {}
                for c in candles:
                    b_time = (c["time"] // 180) * 180
                    if b_time not in buckets:
                        buckets[b_time] = {
                            "time": b_time,
                            "open": c["open"],
                            "high": c["high"],
                            "low": c["low"],
                            "close": c["close"],
                            "volume": c["volume"],
                        }
                    else:
                        b = buckets[b_time]
                        b["high"] = max(b["high"], c["high"])
                        b["low"] = min(b["low"], c["low"])
                        b["close"] = c["close"]
                        b["volume"] += c["volume"]
                candles = [buckets[k] for k in sorted(buckets.keys())]

            # Compute SMAs (20, 50, 150, 200) and EMAs (20, 50) for institutional trend confluence
            closes = [c["close"] for c in candles]
            k20, k50 = 2.0 / 21.0, 2.0 / 51.0
            ema20_val: Optional[float] = None
            ema50_val: Optional[float] = None
            for i, c in enumerate(candles):
                c["ma20"] = round(sum(closes[i - 19 : i + 1]) / 20.0, 2) if i >= 19 else None
                c["ma50"] = round(sum(closes[i - 49 : i + 1]) / 50.0, 2) if i >= 49 else None
                c["ma150"] = round(sum(closes[i - 149 : i + 1]) / 150.0, 2) if i >= 149 else None
                c["ma200"] = round(sum(closes[i - 199 : i + 1]) / 200.0, 2) if i >= 199 else None
                if i == 19:
                    ema20_val = sum(closes[:20]) / 20.0
                elif i > 19 and ema20_val is not None:
                    ema20_val = (closes[i] - ema20_val) * k20 + ema20_val
                if i == 49:
                    ema50_val = sum(closes[:50]) / 50.0
                elif i > 49 and ema50_val is not None:
                    ema50_val = (closes[i] - ema50_val) * k50 + ema50_val
                c["ema20"] = round(ema20_val, 2) if ema20_val is not None else None
                c["ema50"] = round(ema50_val, 2) if ema50_val is not None else None

            with self._cache_lock:
                if len(self._stock_candle_cache) >= 100 and cache_key not in self._stock_candle_cache:
                    self._stock_candle_cache.popitem(last=False)
                self._stock_candle_cache[cache_key] = {"candles": candles, "timestamp": now}
                self._stock_candle_cache.move_to_end(cache_key)
            return candles
        except Exception as e:
            logger.debug(f"Stock candle fetch notice for {sym} ({timeframe}): {e}")
            with self._cache_lock:
                cached = self._stock_candle_cache.get(cache_key)
                if cached and cached.get("candles"):
                    return cached["candles"]
            return None

    def generate_candles(self, symbol: str, timeframe: str = "D", count: int = 0) -> List[Dict[str, Any]]:
        """
        Fetches real historical OHLCV exchange candles with moving averages (20, 50, 200)
        for any Indian equity or index. Returns [] if upstream is unreachable and no cache exists.
        """
        sym = self._normalize_nse_symbol(symbol)
        real_candles = self._fetch_stock_candles(sym, timeframe)
        return real_candles or []

    @staticmethod
    def _parse_clean_float(raw: Any) -> Optional[float]:
        if raw is None:
            return None
        s = str(raw).replace(",", "").replace("%", "").replace("+", "").replace("₹", "").replace("Cr.", "").strip()
        if not s or s in ("-", "NA", "N/A", "None"):
            return None
        try:
            v = float(s)
            return v if math.isfinite(v) else None
        except ValueError:
            return None

    def _fetch_nse_bhavcopy_map(self, force_refresh: bool = False) -> Dict[str, Dict[str, Any]]:
        """
        Downloads NSE's official daily Full Bhavcopy (`sec_bhavdata_full_DDMMYYYY.csv`) once per day
        covering ALL listed NSE stocks (series, turnover, trade count, delivery qty & delivery %).
        Cached in RAM + Supabase `settings` (`nse_bhavcopy_cache`).
        """
        cache = getattr(self, "_bhavcopy_cache", None)
        now = time.time()
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today_iso = datetime.datetime.now(ist_tz).date().isoformat()

        if not force_refresh and isinstance(cache, dict):
            if cache.get("fetched_date") == today_iso and cache.get("map"):
                return cache["map"]
            if not cache.get("map") and (now - float(cache.get("_ts") or 0)) < 1800:
                return {}

        if not force_refresh and not cache:
            try:
                from .supabase_service import supabase_service
                if supabase_service.is_active:
                    db_hit = supabase_service.get_market_cache("nse_bhavcopy_cache", max_age_secs=36 * 3600)
                    if isinstance(db_hit, dict) and db_hit.get("fetched_date") == today_iso and db_hit.get("map"):
                        self._bhavcopy_cache = {"_ts": now, **db_hit}
                        return db_hit["map"]
            except Exception:
                pass

        today_ist = datetime.datetime.now(ist_tz).date()
        bhav_map: Dict[str, Dict[str, Any]] = {}
        bhav_date = None
        preferred_rank = {"EQ": 3, "BE": 2, "BZ": 2, "SM": 1, "ST": 1}

        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Accept": "text/csv,*/*",
            }
            with httpx.Client(headers=headers, timeout=8.0, follow_redirects=True) as client:
                for delta in range(0, 7):
                    dt = today_ist - datetime.timedelta(days=delta)
                    if dt.weekday() >= 5:
                        continue
                    ds = dt.strftime("%d%m%Y")
                    url = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ds}.csv"
                    try:
                        resp = client.get(url)
                        if resp.status_code != 200 or "DELIV_PER" not in resp.text:
                            continue
                        reader = csv.DictReader(io.StringIO(resp.text))
                        for row in reader:
                            clean = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
                            sym = (clean.get("SYMBOL") or "").upper()
                            series = (clean.get("SERIES") or "").upper()
                            if not sym or series not in preferred_rank:
                                continue
                            existing = bhav_map.get(sym)
                            if existing and preferred_rank.get(existing.get("series", ""), 0) > preferred_rank[series]:
                                continue
                            turnover_lacs = self._parse_clean_float(clean.get("TURNOVER_LACS"))
                            deliv_pct = self._parse_clean_float(clean.get("DELIV_PER"))
                            deliv_qty_f = self._parse_clean_float(clean.get("DELIV_QTY"))
                            traded_qty_f = self._parse_clean_float(clean.get("TTL_TRD_QNTY"))
                            trades_f = self._parse_clean_float(clean.get("NO_OF_TRADES"))
                            bhav_map[sym] = {
                                "series": series,
                                "date": clean.get("DATE1") or dt.strftime("%d-%b-%Y"),
                                "turnover_cr": round(turnover_lacs / 100.0, 2) if turnover_lacs is not None else None,
                                "no_of_trades": int(trades_f) if trades_f is not None else 0,
                                "traded_qty": int(traded_qty_f) if traded_qty_f is not None else 0,
                                "deliv_qty": int(deliv_qty_f) if deliv_qty_f is not None else None,
                                "deliv_pct": round(deliv_pct, 2) if deliv_pct is not None else None,
                            }
                        if bhav_map:
                            bhav_date = dt.strftime("%d-%b-%Y")
                            break
                    except Exception:
                        continue
        except Exception as e:
            logger.debug(f"NSE bhavcopy fetch notice: {e}")

        payload = {"fetched_date": today_iso, "bhav_date": bhav_date, "map": bhav_map}
        self._bhavcopy_cache = {"_ts": now, **payload}
        if bhav_map:
            logger.info(f"NSE Full Bhavcopy loaded: date={bhav_date}, symbols={len(bhav_map)}")
            try:
                from .supabase_service import supabase_service
                if supabase_service.is_active:
                    supabase_service.set_market_cache("nse_bhavcopy_cache", payload)
            except Exception:
                pass
        return bhav_map

    def get_bhavcopy_entry(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Returns latest NSE Full Bhavcopy row (series, turnover_cr, no_of_trades, deliv_pct) for a symbol."""
        sym = symbol.strip().upper().replace(".NS", "")
        bmap = self._fetch_nse_bhavcopy_map()
        return bmap.get(sym)

    def _fetch_screener_snapshot(self, symbol: str) -> Dict[str, Any]:
        """
        Single unified Screener.in fetch per symbol extracting:
        - Fundamentals: P/E, Market Cap, ROCE, ROE, Debt/Eq (ratios OR Balance Sheet Borrowings/Equity)
        - Growth: TTM & Quarterly YoY PAT growth, TTM & Quarterly YoY Sales growth, OPM %
        - Forensics: Operating Cash Flow (CFO), Net Profit (PAT), CFO/PAT cash conversion ratio
        - Shareholding: Promoters, FIIs, DIIs, Government, Public, QoQ deltas, Shareholder count, Pledged % (if shown)
        Bounded 24h cache (300s on transient failure, max 500 symbols).
        """
        import re

        sym = symbol.strip().upper()
        cache = getattr(self, "_screener_cache", None)
        if cache is None:
            cache = {}
            self._screener_cache = cache

        now = time.time()
        cached = cache.get(sym)
        if cached:
            has_data = bool(cached["data"].get("has_fundamentals") or cached["data"].get("shareholding", {}).get("available"))
            ttl = 86400 if has_data else 300
            if (now - cached["_ts"]) < ttl:
                return cached["data"]

        fundamentals: Dict[str, Optional[float]] = {
            "pe": None,
            "market_cap_cr": None,
            "roce": None,
            "roe": None,
            "debt_eq": None,
            "pat_growth": None,
            "pat_growth_qtr_yoy": None,
            "sales_growth": None,
            "sales_growth_qtr_yoy": None,
            "opm_pct": None,
            "cfo_latest": None,
            "net_profit_latest": None,
            "cfo_to_pat": None,
            "pledged_pct": None,
        }
        shareholding: Dict[str, Any] = {
            "symbol": sym,
            "available": False,
            "quarter": None,
            "breakdown": [],
            "shareholders": None,
            "promoter_pct": None,
            "fii_pct": None,
            "dii_pct": None,
            "public_pct": None,
            "govt_pct": None,
            "inst_pct": None,
            "promoter_delta_qoq": None,
            "fii_delta_qoq": None,
            "dii_delta_qoq": None,
            "inst_delta_qoq": None,
            "pledged_pct": None,
        }

        def _strip_cell(raw_html: str) -> str:
            return re.sub(r"<[^>]+>", "", raw_html).replace("&nbsp;", " ").replace("+", "").strip()

        def _extract_table_rows(section_html: str) -> List[List[str]]:
            rows_out: List[List[str]] = []
            for r_html in re.findall(r"<tr[^>]*>(.*?)</tr>", section_html, re.S):
                cells = [_strip_cell(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r_html, re.S)]
                if cells:
                    rows_out.append(cells)
            return rows_out

        def _latest_valid_num(cells: List[str]) -> Optional[float]:
            for cell in reversed(cells[1:]):
                v = self._parse_clean_float(cell)
                if v is not None:
                    return v
            return None

        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
        try:
            with httpx.Client(headers=headers, timeout=5.0, follow_redirects=True) as client:
                for path in (f"/company/{sym}/consolidated/", f"/company/{sym}/"):
                    resp = client.get(f"https://www.screener.in{path}")
                    if resp.status_code != 200 or "Stock P/E" not in resp.text:
                        continue
                    html = resp.text

                    # 1. Top Key Ratios
                    ratios = re.findall(
                        r'<span class="name">\s*([^<]+?)\s*</span>.*?<span class="number">([^<]+)</span>',
                        html,
                        re.S,
                    )
                    for k, v in ratios:
                        name_l = k.strip().lower()
                        val = self._parse_clean_float(v)
                        if val is None:
                            continue
                        if "stock p/e" in name_l and fundamentals["pe"] is None:
                            fundamentals["pe"] = val
                        elif "market cap" in name_l and fundamentals["market_cap_cr"] is None:
                            fundamentals["market_cap_cr"] = val
                        elif name_l == "roce" and fundamentals["roce"] is None:
                            fundamentals["roce"] = val
                        elif name_l == "roe" and fundamentals["roe"] is None:
                            fundamentals["roe"] = val
                        elif "debt to equity" in name_l and fundamentals["debt_eq"] is None:
                            fundamentals["debt_eq"] = val
                        elif "pledged" in name_l and fundamentals["pledged_pct"] is None:
                            fundamentals["pledged_pct"] = val
                        elif ("profit growth" in name_l or "qtr profit var" in name_l) and fundamentals["pat_growth"] is None:
                            fundamentals["pat_growth"] = val

                    if fundamentals["roce"] is None and fundamentals["roe"] is not None:
                        fundamentals["roce"] = fundamentals["roe"]

                    # 2. Balance Sheet -> real Debt/Equity = Borrowings / (Equity Capital + Reserves)
                    if fundamentals["debt_eq"] is None and 'id="balance-sheet"' in html:
                        bs = html.split('id="balance-sheet"', 1)[1].split("</section>", 1)[0]
                        eq_cap = reserves = borrowings = None
                        for cells in _extract_table_rows(bs)[1:]:
                            lbl = cells[0].lower()
                            if lbl == "equity capital" and eq_cap is None:
                                eq_cap = _latest_valid_num(cells)
                            elif lbl == "reserves" and reserves is None:
                                reserves = _latest_valid_num(cells)
                            elif lbl.startswith("borrowings") and borrowings is None:
                                borrowings = _latest_valid_num(cells)
                        total_eq = (eq_cap or 0.0) + (reserves or 0.0)
                        if borrowings is not None and total_eq > 0:
                            fundamentals["debt_eq"] = round(max(0.0, borrowings) / total_eq, 2)

                    # 3. Quarterly Results -> YoY Sales & PAT growth (C in CANSLIM)
                    if 'id="quarters"' in html:
                        qr = html.split('id="quarters"', 1)[1].split("</section>", 1)[0]
                        q_rows = _extract_table_rows(qr)
                        for cells in q_rows[1:]:
                            lbl = cells[0].lower()
                            if "yoy sales growth" in lbl and fundamentals["sales_growth_qtr_yoy"] is None:
                                fundamentals["sales_growth_qtr_yoy"] = _latest_valid_num(cells)
                            elif lbl.startswith("net profit") and fundamentals["pat_growth_qtr_yoy"] is None:
                                nums = [self._parse_clean_float(c) for c in cells[1:]]
                                if len(nums) >= 5 and nums[-1] is not None and nums[-5] is not None and abs(nums[-5]) > 0:
                                    fundamentals["pat_growth_qtr_yoy"] = round(((nums[-1] - nums[-5]) / abs(nums[-5])) * 100.0, 1)

                    # 4. Profit & Loss -> TTM Sales & Profit growth + latest Net Profit + OPM %
                    if 'id="profit-loss"' in html:
                        pl = html.split('id="profit-loss"', 1)[1].split("</section>", 1)[0]
                        for cells in _extract_table_rows(pl)[1:]:
                            lbl = cells[0].lower()
                            if lbl.startswith("sales growth") and fundamentals["sales_growth"] is None:
                                fundamentals["sales_growth"] = _latest_valid_num(cells)
                            elif lbl.startswith("opm") and fundamentals["opm_pct"] is None:
                                fundamentals["opm_pct"] = _latest_valid_num(cells)
                            elif lbl.startswith("net profit") and fundamentals["net_profit_latest"] is None:
                                # Prefer penultimate column (last full FY) over TTM to align with annual CFO
                                nums = [self._parse_clean_float(c) for c in cells[1:]]
                                vals = [n for n in nums if n is not None]
                                if len(vals) >= 2 and "ttm" in (q_txt := pl.lower()):
                                    fundamentals["net_profit_latest"] = vals[-2]
                                elif vals:
                                    fundamentals["net_profit_latest"] = vals[-1]
                        for r_tbl in re.findall(r'<table class="ranges-table">(.*?)</table>', pl, re.S):
                            title = _strip_cell(r_tbl).lower()
                            tds = [_strip_cell(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r_tbl, re.S)]
                            # tds come in pairs: ['3 Years:', '16%', 'TTM:', '13%']
                            pairs = {tds[i].lower().rstrip(":"): self._parse_clean_float(tds[i + 1]) for i in range(0, len(tds) - 1, 2)}
                            if "compounded sales growth" in title and fundamentals["sales_growth"] is None:
                                fundamentals["sales_growth"] = pairs.get("ttm") if pairs.get("ttm") is not None else pairs.get("3 years")
                            elif "compounded profit growth" in title and fundamentals["pat_growth"] is None:
                                fundamentals["pat_growth"] = pairs.get("ttm") if pairs.get("ttm") is not None else pairs.get("3 years")

                    # 5. Cash Flow -> Operating Cash Flow (CFO) vs PAT forensic ratio
                    if 'id="cash-flow"' in html:
                        cf = html.split('id="cash-flow"', 1)[1].split("</section>", 1)[0]
                        for cells in _extract_table_rows(cf)[1:]:
                            lbl = cells[0].lower()
                            if "cash from operating activity" in lbl:
                                fundamentals["cfo_latest"] = _latest_valid_num(cells)
                                break
                    if (
                        fundamentals["cfo_latest"] is not None
                        and fundamentals["net_profit_latest"] is not None
                        and fundamentals["net_profit_latest"] > 0
                    ):
                        fundamentals["cfo_to_pat"] = round(
                            fundamentals["cfo_latest"] / fundamentals["net_profit_latest"], 2
                        )

                    # 6. Shareholding Pattern (quarterly table)
                    if 'id="shareholding"' in html:
                        sec = html.split('id="shareholding"', 1)[1].split("</section>", 1)[0]
                        sh_rows = _extract_table_rows(sec)
                        if sh_rows:
                            latest_q = sh_rows[0][-1] if len(sh_rows[0]) >= 2 else None
                            color_map = {
                                "Promoters": "#10b981",
                                "FIIs": "#06b6d4",
                                "DIIs": "#3b82f6",
                                "Public": "#f59e0b",
                                "Government": "#a855f7",
                            }
                            breakdown = []
                            seen_labels = set()
                            shareholders = None
                            for cells in sh_rows[1:]:
                                if len(cells) < 2 or not cells[0]:
                                    continue
                                label = cells[0]
                                if "Shareholders" in label and not shareholders:
                                    shareholders = cells[-1]
                                    continue
                                if label in color_map and label not in seen_labels:
                                    seen_labels.add(label)
                                    latest_val = self._parse_clean_float(cells[-1])
                                    prev_val = self._parse_clean_float(cells[-2]) if len(cells) >= 3 else None
                                    if latest_val is None:
                                        continue
                                    delta = round(latest_val - prev_val, 2) if prev_val is not None else None
                                    breakdown.append({
                                        "label": label,
                                        "pct": round(latest_val, 2),
                                        "delta": delta,
                                        "color": color_map[label],
                                    })
                            if breakdown:
                                by_lbl = {b["label"]: b for b in breakdown}
                                prom = by_lbl.get("Promoters", {})
                                fii = by_lbl.get("FIIs", {})
                                dii = by_lbl.get("DIIs", {})
                                pub = by_lbl.get("Public", {})
                                govt = by_lbl.get("Government", {})
                                fii_p = float(fii.get("pct") or 0.0)
                                dii_p = float(dii.get("pct") or 0.0)
                                fii_d = fii.get("delta")
                                dii_d = dii.get("delta")
                                inst_d = round((fii_d or 0.0) + (dii_d or 0.0), 2) if (fii_d is not None or dii_d is not None) else None
                                shareholding = {
                                    "symbol": sym,
                                    "available": True,
                                    "quarter": latest_q,
                                    "breakdown": breakdown,
                                    "shareholders": shareholders,
                                    "promoter_pct": prom.get("pct"),
                                    "fii_pct": round(fii_p, 2) if fii else 0.0,
                                    "dii_pct": round(dii_p, 2) if dii else 0.0,
                                    "public_pct": pub.get("pct"),
                                    "govt_pct": govt.get("pct"),
                                    "inst_pct": round(fii_p + dii_p, 2),
                                    "promoter_delta_qoq": prom.get("delta"),
                                    "fii_delta_qoq": fii_d,
                                    "dii_delta_qoq": dii_d,
                                    "inst_delta_qoq": inst_d,
                                    "pledged_pct": fundamentals["pledged_pct"],
                                }

                    if fundamentals["pe"] is not None or fundamentals["roce"] is not None or shareholding["available"]:
                        break
        except Exception as e:
            logger.debug(f"Screener snapshot notice for {sym}: {e}")

        # Yahoo Finance quoteSummary fallback for missing core fundamental fields
        if any(fundamentals[k] is None for k in ("pe", "roce", "debt_eq", "pat_growth", "sales_growth")):
            try:
                y_url = (
                    f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{sym}.NS"
                    "?modules=financialData,defaultKeyStatistics,summaryDetail"
                )
                with httpx.Client(headers=headers, timeout=4.0, follow_redirects=True) as client:
                    yr = client.get(y_url)
                    if yr.status_code == 200:
                        result_list = (yr.json().get("quoteSummary") or {}).get("result") or []
                        if result_list:
                            block = result_list[0]
                            fin = block.get("financialData") or {}
                            sd = block.get("summaryDetail") or {}
                            if fundamentals["pe"] is None and isinstance((sd.get("trailingPE") or {}).get("raw"), (int, float)):
                                fundamentals["pe"] = round(float(sd["trailingPE"]["raw"]), 2)
                            if fundamentals["roce"] is None and isinstance((fin.get("returnOnEquity") or {}).get("raw"), (int, float)):
                                fundamentals["roce"] = round(float(fin["returnOnEquity"]["raw"]) * 100.0, 1)
                            if fundamentals["debt_eq"] is None and isinstance((fin.get("debtToEquity") or {}).get("raw"), (int, float)):
                                fundamentals["debt_eq"] = round(float(fin["debtToEquity"]["raw"]) / 100.0, 2)
                            if fundamentals["pat_growth"] is None and isinstance((fin.get("earningsGrowth") or {}).get("raw"), (int, float)):
                                fundamentals["pat_growth"] = round(float(fin["earningsGrowth"]["raw"]) * 100.0, 1)
                            if fundamentals["sales_growth"] is None and isinstance((fin.get("revenueGrowth") or {}).get("raw"), (int, float)):
                                fundamentals["sales_growth"] = round(float(fin["revenueGrowth"]["raw"]) * 100.0, 1)
            except Exception:
                pass

        # Backfill headline pat_growth from quarterly YoY if annual/TTM missing
        if fundamentals["pat_growth"] is None and fundamentals["pat_growth_qtr_yoy"] is not None:
            fundamentals["pat_growth"] = fundamentals["pat_growth_qtr_yoy"]
        if fundamentals["sales_growth"] is None and fundamentals["sales_growth_qtr_yoy"] is not None:
            fundamentals["sales_growth"] = fundamentals["sales_growth_qtr_yoy"]

        has_fundamentals = any(
            fundamentals[k] is not None
            for k in ("pe", "roce", "pat_growth", "sales_growth", "debt_eq", "cfo_to_pat")
        )
        snapshot = {
            "symbol": sym,
            "has_fundamentals": has_fundamentals,
            "fundamentals": fundamentals,
            "shareholding": shareholding,
        }
        if len(cache) >= 500:
            cache.pop(next(iter(cache)), None)
        cache[sym] = {"_ts": now, "data": snapshot}
        return snapshot

    def _fetch_live_fundamentals(self, symbol: str) -> Dict[str, Optional[float]]:
        """Returns live fundamental + forensic metrics from the unified Screener snapshot (with Yahoo fallback)."""
        return self._fetch_screener_snapshot(symbol)["fundamentals"]

    def get_stock_profile(self, symbol: str, include_live_fundamentals: bool = True) -> Dict[str, Any]:
        sym = self._normalize_nse_symbol(symbol)

        if sym in self.stock_meta:
            meta = self.stock_meta[sym]
        else:
            # Check if constituent of any active NSE Index
            all_index_syms = set()
            for idx in self.indices.values():
                all_index_syms.update(idx.get("symbols", []))

            if sym in all_index_syms:
                meta = {
                    "name": f"{sym} Ltd",
                    "sector": "Diversified",
                    "base_price": self.get_live_price(sym),
                    "pe": None,
                    "roce": None,
                    "debt_eq": None,
                    "pat_growth": None,
                }
            else:
                index_aliases = ["SMALLCAP", "MIDCAP", "NIFTY", "BANKNIFTY", "AUTO", "IT", "PHARMA", "METAL", "FMCG"]
                if sym in self.indices or any(a in sym for a in index_aliases):
                    raise ValueError(f"'{symbol}' is an Index, not a stock ticker. Please select it in the Index Scanner.")

                # Check full 2,000+ NSE EQUITY_L.csv master list
                matched_nse = None
                try:
                    from .ipo_service import ipo_tracker_service
                    for item in ipo_tracker_service.fetch_recent_listings(days=36500):
                        if (item.get("symbol") or "").upper() == sym:
                            matched_nse = item
                            break
                except Exception:
                    matched_nse = None

                if matched_nse:
                    meta = {
                        "name": matched_nse.get("company_name") or f"{sym} Ltd",
                        "sector": "NSE Equity",
                        "base_price": self.get_live_price(sym),
                        "pe": None,
                        "roce": None,
                        "debt_eq": None,
                        "pat_growth": None,
                    }
                    if len(self.stock_meta) < 5000:
                        self.stock_meta[sym] = meta
                else:
                    raise ValueError(f"Ticker '{symbol}' is not a recognized constituent in the NSE database.")

        live_fund = self._fetch_live_fundamentals(sym) if (include_live_fundamentals and (meta.get("pe") is None or meta.get("roce") is None)) else {}
        live_price = self.get_live_price(sym)
        return {
            "symbol": sym,
            "name": meta["name"],
            "sector": meta["sector"],
            "ltp": live_price,
            "pe_ratio": live_fund.get("pe") if live_fund.get("pe") is not None else meta.get("pe"),
            "market_cap_cr": live_fund.get("market_cap_cr"),
            "roce_pct": live_fund.get("roce") if live_fund.get("roce") is not None else meta.get("roce"),
            "roe_pct": live_fund.get("roe"),
            "debt_to_equity": live_fund.get("debt_eq") if live_fund.get("debt_eq") is not None else meta.get("debt_eq"),
            "pat_growth_yoy": live_fund.get("pat_growth") if live_fund.get("pat_growth") is not None else meta.get("pat_growth"),
            "pat_growth_qtr_yoy": live_fund.get("pat_growth_qtr_yoy"),
            "sales_growth_yoy": live_fund.get("sales_growth"),
            "sales_growth_qtr_yoy": live_fund.get("sales_growth_qtr_yoy"),
            "opm_pct": live_fund.get("opm_pct"),
            "cfo_latest": live_fund.get("cfo_latest"),
            "net_profit_latest": live_fund.get("net_profit_latest"),
            "cfo_to_pat": live_fund.get("cfo_to_pat"),
            "pledged_pct": live_fund.get("pledged_pct"),
        }

    def get_shareholding_pattern(self, symbol: str) -> Dict[str, Any]:
        """
        Returns latest quarterly Indian shareholding breakdown (Promoters, FIIs, DIIs, Public, Govt)
        and QoQ institutional deltas from the unified Screener.in snapshot cache.
        """
        return self._fetch_screener_snapshot(symbol)["shareholding"]

    def get_corporate_events(self, symbol: str) -> Dict[str, Any]:
        """
        Fetches upcoming NSE Financial Results & Corporate Actions (Dividend, Bonus, Split)
        within the next 30 days (24h bounded cache, non-blocking fail-open).
        """
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        cache = getattr(self, "_events_cache", None)
        if cache is None:
            cache = {}
            self._events_cache = cache

        now = time.time()
        cached = cache.get(sym)
        if cached and (now - cached["_ts"]) < 86400:
            return cached["data"]

        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today_ist = datetime.datetime.now(ist_tz).date()
        cutoff_30d = today_ist + datetime.timedelta(days=30)

        events: List[Dict[str, Any]] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions",
        }

        def _parse_nse_date(raw: str) -> Optional[datetime.date]:
            s = (raw or "").strip()
            if not s or s == "-":
                return None
            for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
                try:
                    return datetime.datetime.strptime(s, fmt).date()
                except ValueError:
                    continue
            return None

        try:
            with httpx.Client(headers=headers, timeout=5.0, follow_redirects=True) as client:
                client.get("https://www.nseindia.com")
                r_cal = client.get(f"https://www.nseindia.com/api/event-calendar?index=equities&symbol={sym}")
                if r_cal.status_code == 200 and isinstance(r_cal.json(), list):
                    for row in r_cal.json():
                        dt = _parse_nse_date(row.get("date", ""))
                        if dt and today_ist <= dt <= cutoff_30d:
                            purpose = (row.get("purpose") or "Board Event").strip()
                            days_away = (dt - today_ist).days
                            is_earnings = "result" in purpose.lower()
                            events.append({
                                "type": "EARNINGS" if is_earnings else "BOARD_EVENT",
                                "title": purpose,
                                "detail": (row.get("bm_desc") or "")[:140].strip(),
                                "date": dt.strftime("%d-%b-%Y"),
                                "days_away": days_away,
                                "risk_level": "HIGH" if (is_earnings and days_away <= 7) else "INFO",
                            })

                r_act = client.get(f"https://www.nseindia.com/api/corporates-corporateActions?index=equities&symbol={sym}")
                if r_act.status_code == 200 and isinstance(r_act.json(), list):
                    for row in r_act.json():
                        dt = _parse_nse_date(row.get("exDate", ""))
                        if dt and today_ist <= dt <= cutoff_30d:
                            subj = (row.get("subject") or "Corporate Action").strip()
                            days_away = (dt - today_ist).days
                            events.append({
                                "type": "CORPORATE_ACTION",
                                "title": subj,
                                "detail": f"Ex-Date: {dt.strftime('%d-%b-%Y')}",
                                "date": dt.strftime("%d-%b-%Y"),
                                "days_away": days_away,
                                "risk_level": "MEDIUM" if days_away <= 10 else "INFO",
                            })
        except Exception as e:
            logger.debug(f"NSE corporate events skip for {sym}: {e}")

        events.sort(key=lambda x: x["days_away"])
        has_high_risk = any(e["risk_level"] == "HIGH" for e in events)
        result = {
            "symbol": sym,
            "events": events[:5],
            "has_high_risk": has_high_risk,
        }

        if len(cache) >= 300:
            oldest_key = next(iter(cache))
            cache.pop(oldest_key, None)
        cache[sym] = {"_ts": now, "data": result}
        return result

    def get_stock_news_sentiment(self, symbol: str) -> Dict[str, Any]:
        """
        Fetches recent public headlines from Yahoo Finance RSS for {symbol}.NS
        and merges upcoming NSE event risk (1h bounded cache, fail-open).
        """
        import xml.etree.ElementTree as ET

        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        cache = getattr(self, "_news_cache", None)
        if cache is None:
            cache = {}
            self._news_cache = cache

        now = time.time()
        cached = cache.get(sym)
        if cached and (now - cached["_ts"]) < 3600:
            return cached["data"]

        pos_words = ("surge", "rally", "profit", "beat", "growth", "upgrade", "win", "order", "record", "expansion", "buyback", "dividend", "high")
        neg_words = ("fall", "drop", "loss", "miss", "downgrade", "probe", "penalty", "fraud", "debt", "weak", "cut", "slump", "warning", "lawsuit")

        headlines: List[str] = []
        polarity_score = 0
        try:
            url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={sym}.NS&region=IN&lang=en-IN"
            with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=3.0, follow_redirects=True) as client:
                r = client.get(url)
                if r.status_code == 200 and r.text.strip().startswith("<"):
                    root = ET.fromstring(r.text)
                    for item in root.findall(".//item")[:5]:
                        title = (item.findtext("title") or "").strip()
                        if title:
                            headlines.append(title[:160])
                            tl = title.lower()
                            polarity_score += sum(1 for w in pos_words if w in tl)
                            polarity_score -= sum(1 for w in neg_words if w in tl)
        except Exception:
            pass

        sentiment_label = "BULLISH" if polarity_score >= 2 else ("BEARISH" if polarity_score <= -2 else "NEUTRAL")
        events_info = self.get_corporate_events(sym)
        result = {
            "symbol": sym,
            "sentiment_label": sentiment_label,
            "polarity_score": polarity_score,
            "headline_count": len(headlines),
            "headlines": headlines[:3],
            "upcoming_high_risk_event": bool(events_info.get("has_high_risk")),
            "upcoming_events": [e.get("title") for e in (events_info.get("events") or [])[:2]],
        }
        if len(cache) >= 300:
            cache.pop(next(iter(cache)), None)
        cache[sym] = {"_ts": now, "data": result}
        return result

# Global singleton
market_data_engine = MarketDataEngine()

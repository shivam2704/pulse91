"""
pulse91/core/services/ipo_service.py
Tracks NSE Mainboard (EQ) IPOs listed within the last 1 year using NSE's official
EQUITY_L.csv master list and evaluates them via the 5-Pillar Confluence Engine.
"""

import csv
import io
import time
import datetime
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional
import httpx

from .market_data import market_data_engine
from ..quant import confluence_engine

logger = logging.getLogger("pulse91.ipo")

NSE_EQUITY_MASTER_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
_MASTER_TTL_SECS = 7 * 24 * 3600  # 1-week cache for NSE equity master list
_SCAN_TTL_SECS = 15 * 60


class IPOTrackerService:
    def __init__(self):
        self._core_symbols = set(market_data_engine.stock_meta.keys())
        self._master_cache: List[Dict[str, Any]] = []
        self._master_fetched_at: float = 0.0
        self._scan_cache: Dict[str, Dict[str, Any]] = {}

    def fetch_recent_listings(self, days: int = 365, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Fetches NSE EQ equities listed within the last `days` days (newest first)."""
        now = time.time()
        if force_refresh or not self._master_cache or (now - self._master_fetched_at) > _MASTER_TTL_SECS:
            try:
                with httpx.Client(
                    headers={"User-Agent": "Mozilla/5.0 (compatible; Pulse91/1.0)"},
                    timeout=8.0,
                    follow_redirects=True,
                ) as client:
                    res = client.get(NSE_EQUITY_MASTER_URL)
                    res.raise_for_status()
                    rows = list(csv.DictReader(io.StringIO(res.text)))
                    parsed: List[Dict[str, Any]] = []
                    for row in rows:
                        series = (row.get(" SERIES") or row.get("SERIES") or "").strip()
                        if series != "EQ":
                            continue
                        sym = (row.get("SYMBOL") or "").strip().upper()
                        name = (row.get("NAME OF COMPANY") or "").strip()
                        date_str = (row.get(" DATE OF LISTING") or row.get("DATE OF LISTING") or "").strip()
                        isin = (row.get(" ISIN NUMBER") or row.get("ISIN NUMBER") or "").strip()
                        if not sym or not date_str:
                            continue
                        try:
                            listing_dt = datetime.datetime.strptime(date_str, "%d-%b-%Y").date()
                        except ValueError:
                            continue
                        parsed.append({
                            "symbol": sym,
                            "company_name": name or f"{sym} Ltd",
                            "listing_date": listing_dt.isoformat(),
                            "listing_dt": listing_dt,
                            "isin": isin,
                        })
                    parsed.sort(key=lambda x: x["listing_dt"], reverse=True)
                    if parsed:
                        self._master_cache = parsed
                        self._master_fetched_at = now
            except Exception as e:
                logger.warning(f"Failed to fetch NSE EQUITY_L.csv: {e}")

        cutoff = datetime.date.today() - datetime.timedelta(days=days)
        today = datetime.date.today()
        recent = []
        for item in self._master_cache:
            if item["listing_dt"] >= cutoff:
                recent.append({
                    "symbol": item["symbol"],
                    "company_name": item["company_name"],
                    "listing_date": item["listing_date"],
                    "days_since_listing": max(0, (today - item["listing_dt"]).days),
                    "isin": item["isin"],
                })
        return recent

    def _evaluate_symbols(self, target_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        meta_by_sym = {item["symbol"]: item for item in target_items}
        for item in target_items:
            sym = item["symbol"]
            if sym not in market_data_engine.stock_meta:
                market_data_engine.stock_meta[sym] = {
                    "name": item["company_name"],
                    "sector": "Recent IPO",
                    "base_price": 0.0,
                    "pe": 28.0,
                    "roce": 16.0,
                    "debt_eq": 0.3,
                    "pat_growth": 18.0,
                }

        def _eval_one(sym: str) -> Optional[Dict[str, Any]]:
            try:
                res = confluence_engine.evaluate_stock(sym)
                ipo_info = meta_by_sym.get(sym, {})
                res["listing_date"] = ipo_info.get("listing_date")
                res["days_since_listing"] = ipo_info.get("days_since_listing")
                return res
            except Exception:
                return None

        symbols = [item["symbol"] for item in target_items]
        with ThreadPoolExecutor(max_workers=24) as executor:
            evaluated = [r for r in executor.map(_eval_one, symbols) if r is not None]
        evaluated.sort(key=lambda x: x["confluence_score"], reverse=True)
        return evaluated

    def warm_full_1y_cache(self, force_refresh: bool = False) -> None:
        """Evaluates ALL 1-year NSE IPOs so Top-N rankings are 100% exhaustive."""
        all_recent = self.fetch_recent_listings(days=365, force_refresh=force_refresh)
        if not all_recent:
            return
        evaluated = self._evaluate_symbols(all_recent)
        self._full_1y_evaluated = evaluated
        self._full_1y_ts = time.time()
        logger.info(f"IPO full 1Y cache warmed: evaluated {len(evaluated)} / {len(all_recent)} listings.")

    def scan_recent_ipos(self, days: int = 365, limit: int = 45, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Returns the true Top `limit` IPOs (`score >= 65.0`) within `days` from the full 1-year universe.
        """
        now = time.time()
        full_eval = getattr(self, "_full_1y_evaluated", None)
        full_ts = getattr(self, "_full_1y_ts", 0.0)

        if force_refresh:
            # Explicit Refresh: re-evaluate the full 1Y universe so results never shrink to a small sample
            self.warm_full_1y_cache(force_refresh=True)
            full_eval = getattr(self, "_full_1y_evaluated", None)
        elif (not full_eval or (now - full_ts) > 3600) and not getattr(self, "_warming_in_progress", False):
            self._warming_in_progress = True
            import threading

            def _bg():
                try:
                    self.warm_full_1y_cache(force_refresh=False)
                finally:
                    self._warming_in_progress = False

            threading.Thread(target=_bg, daemon=True).start()

        all_recent = self.fetch_recent_listings(days=days, force_refresh=False)

        if full_eval:
            cutoff_iso = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
            in_window = [
                r for r in full_eval
                if (r.get("listing_date") or "") >= cutoff_iso and r.get("confluence_score", 0) >= 65.0
            ]
            evaluated_total = len(in_window)
            rankings = in_window[:limit]
            is_exhaustive = True
        else:
            cache_key = f"{days}:{limit}"
            cached = self._scan_cache.get(cache_key)
            if not force_refresh and cached and (now - cached["_ts"]) < _SCAN_TTL_SECS:
                return cached["data"]
            known_items = [x for x in all_recent if x["symbol"] in self._core_symbols]
            selected = {x["symbol"]: x for x in known_items[:limit]}
            remaining = limit - len(selected)
            if remaining > 0:
                pool = [x for x in all_recent if x["symbol"] not in selected]
                step_indices = sorted({int(i * len(pool) / remaining) for i in range(remaining)})
                for idx in step_indices:
                    selected[pool[idx]["symbol"]] = pool[idx]
            all_evaluated = self._evaluate_symbols(list(selected.values()))
            rankings = [r for r in all_evaluated if r.get("confluence_score", 0) >= 65.0][:limit]
            evaluated_total = len(rankings)
            is_exhaustive = False

        strong_buys = sum(1 for r in rankings if r["verdict"] == "STRONG BUY")
        momentum_buys = sum(1 for r in rankings if r["verdict"] == "MOMENTUM BUY")
        avg_score = round(sum(r["confluence_score"] for r in rankings) / max(1, len(rankings)), 1)

        payload = {
            "days_window": days,
            "total_listed_in_window": len(all_recent),
            "evaluated_count": evaluated_total,
            "returned_count": len(rankings),
            "is_exhaustive": is_exhaustive,
            "scanned_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            "summary": {
                "strong_buy_count": strong_buys,
                "momentum_buy_count": momentum_buys,
                "average_confluence_score": avg_score,
            },
            "rankings": rankings,
        }
        if not is_exhaustive:
            self._scan_cache[f"{days}:{limit}"] = {"_ts": now, "data": payload}
        return payload


ipo_tracker_service = IPOTrackerService()

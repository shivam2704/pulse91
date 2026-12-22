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
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional
import httpx

from .market_data import market_data_engine
from ..quant import confluence_engine

logger = logging.getLogger("pulse91.ipo")

NSE_EQUITY_MASTER_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_IPO_REFERER = "https://www.nseindia.com/market-data/all-upcoming-issues-ipo"
NSE_IPO_CURRENT_URL = "https://www.nseindia.com/api/ipo-current-issue"
NSE_IPO_UPCOMING_URL = "https://www.nseindia.com/api/all-upcoming-issues?category=ipo"
NSE_IPO_DETAIL_URL = "https://www.nseindia.com/api/ipo-detail?symbol={symbol}"
_MASTER_TTL_SECS = 24 * 3600  # Daily cache for NSE equity master list
_OPEN_IPO_TTL_SECS = 15 * 60  # 15-min cache for live Open IPO subscription
_UPCOMING_IPO_TTL_SECS = 24 * 3600  # Daily cache for Upcoming IPOs
_SCAN_TTL_SECS = 15 * 60


class IPOTrackerService:
    def __init__(self):
        self._core_symbols = set(market_data_engine.stock_meta.keys())
        self._master_cache: List[Dict[str, Any]] = []
        self._master_fetched_at: float = 0.0
        self._scan_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()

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
                    "pe": None,
                    "roce": None,
                    "debt_eq": None,
                    "pat_growth": None,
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
        with ThreadPoolExecutor(max_workers=2) as executor:
            evaluated = [r for r in executor.map(_eval_one, symbols) if r is not None]
        import gc
        gc.collect()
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

        # Last 7 days listed IPOs — unfiltered (all newly listed equities, regardless of score)
        recent_7d_raw = self.fetch_recent_listings(days=7, force_refresh=False)
        eval_by_sym: Dict[str, Dict[str, Any]] = {}
        if full_eval:
            for r in full_eval:
                if r.get("symbol"):
                    eval_by_sym[r["symbol"]] = r
        missing_7d = [x for x in recent_7d_raw if x["symbol"] not in eval_by_sym]
        if missing_7d:
            for r in self._evaluate_symbols(missing_7d):
                if r.get("symbol"):
                    eval_by_sym[r["symbol"]] = r

        recently_listed_7d: List[Dict[str, Any]] = []
        for item in recent_7d_raw:
            sym = item["symbol"]
            if sym in eval_by_sym:
                recently_listed_7d.append(eval_by_sym[sym])
            else:
                ltp = market_data_engine.get_live_price(sym)
                recently_listed_7d.append({
                    "symbol": sym,
                    "company_name": item.get("company_name") or sym,
                    "sector": "Recent IPO",
                    "listing_date": item.get("listing_date"),
                    "days_since_listing": item.get("days_since_listing"),
                    "ltp": ltp if ltp and ltp > 0 else None,
                    "confluence_score": None,
                    "verdict": "NEWLY LISTED",
                })

        payload = {
            "days_window": days,
            "total_listed_in_window": len(all_recent),
            "evaluated_count": evaluated_total,
            "returned_count": len(rankings),
            "is_exhaustive": is_exhaustive,
            "scanned_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M:%S IST"),
            "run_mode": "Manual" if force_refresh else "Auto",
            "summary": {
                "strong_buy_count": strong_buys,
                "momentum_buy_count": momentum_buys,
                "average_confluence_score": avg_score,
            },
            "rankings": rankings,
            "recently_listed_7d": recently_listed_7d,
        }
        if not is_exhaustive:
            c_key = f"{days}:{limit}"
            if len(self._scan_cache) >= 20 and c_key not in self._scan_cache:
                self._scan_cache.popitem(last=False)
            self._scan_cache[c_key] = {"_ts": now, "data": payload}
            self._scan_cache.move_to_end(c_key)
        return payload

    @staticmethod
    def _parse_float(val: Any) -> Optional[float]:
        try:
            if val in (None, "", "-", "NA"):
                return None
            return round(float(val), 2)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _compute_ipo_demand_verdict(sub_x: Optional[float], qib_x: Optional[float]) -> str:
        if qib_x is not None and qib_x >= 5.0:
            return "STRONG INSTITUTIONAL"
        if sub_x is None:
            return "LIVE / TRACKING"
        if sub_x >= 10.0:
            return "HIGH DEMAND"
        if sub_x >= 3.0:
            return "HEALTHY DEMAND"
        if sub_x >= 1.0:
            return "MODERATE DEMAND"
        return "LOW DEMAND"

    def _normalize_nse_ipo_rows(self, raw_rows: Any) -> List[Dict[str, Any]]:
        if not isinstance(raw_rows, list):
            return []
        by_key: Dict[str, Dict[str, Any]] = {}
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            name = (row.get("companyName") or "").strip()
            if not name:
                continue
            sym = (row.get("symbol") or "").strip().upper()
            series = (row.get("series") or "EQ").strip().upper()
            sub_x = self._parse_float(row.get("noOfTotalMeantcons") or row.get("noOfTime"))
            cat = (row.get("category") or "").strip().upper()

            key = sym or name.upper()
            prev = by_key.get(key)
            if not prev:
                prev = {
                    "symbol": sym or None,
                    "company_name": name,
                    "board": "SME" if series in ("SM", "ST") else "Mainboard",
                    "series": series,
                    "price_band": (row.get("issuePrice") or "TBA").strip(),
                    "start_date": (row.get("issueStartDate") or "").strip(),
                    "end_date": (row.get("issueEndDate") or "").strip(),
                    "issue_type": (row.get("issueType") or "IPO").strip(),
                    "status": (row.get("status") or "").strip(),
                    "subscription_x": sub_x,
                    "qib_x": None,
                    "nii_x": None,
                    "retail_x": None,
                }
                by_key[key] = prev

            if "QIB" in cat and sub_x is not None:
                prev["qib_x"] = sub_x
            elif ("NII" in cat or "NON" in cat or "HNI" in cat) and sub_x is not None:
                prev["nii_x"] = sub_x
            elif ("RII" in cat or "RETAIL" in cat) and sub_x is not None:
                prev["retail_x"] = sub_x

            if cat == "TOTAL" or (sub_x is not None and (prev["subscription_x"] is None or sub_x > prev["subscription_x"])):
                prev["subscription_x"] = sub_x

        for item in by_key.values():
            item["demand_verdict"] = self._compute_ipo_demand_verdict(item.get("subscription_x"), item.get("qib_x"))
        return list(by_key.values())

    @staticmethod
    def _is_ipo_bidding_closed(end_date_str: str, now_ist: Optional[datetime.datetime] = None) -> bool:
        """Returns True if the IPO bidding window has closed (past 5:00 PM IST on end_date)."""
        raw = (end_date_str or "").strip()
        if not raw:
            return False
        end_dt: Optional[datetime.date] = None
        for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y"):
            try:
                end_dt = datetime.datetime.strptime(raw, fmt).date()
                break
            except ValueError:
                continue
        if end_dt is None:
            return False

        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        current_ist = now_ist or datetime.datetime.now(ist_tz)
        today_ist = current_ist.date()
        if end_dt < today_ist:
            return True
        if end_dt == today_ist and current_ist.time() >= datetime.time(17, 0):
            return True
        return False

    def _enrich_open_ipo_with_detail(self, client: httpx.Client, item: Dict[str, Any]) -> None:
        """Enriches an Open IPO dict in-place with QIB/NII/Retail book from NSE /api/ipo-detail."""
        sym = item.get("symbol")
        if not sym:
            return
        try:
            resp = client.get(NSE_IPO_DETAIL_URL.format(symbol=sym))
            if resp.status_code != 200:
                return
            detail = resp.json()
            if not isinstance(detail, dict):
                return

            cat_rows = (detail.get("activeCat") or {}).get("dataList") or []
            for row in cat_rows:
                if not isinstance(row, dict):
                    continue
                sr = str(row.get("srNo") or "").strip()
                cat_name = str(row.get("category") or "").strip().upper()
                times = self._parse_float(row.get("noOfTotalMeant"))
                bids = self._parse_float(row.get("noOfSharesBid"))

                if sr == "1" or ("QUALIFIED INSTITUTIONAL" in cat_name and "(" not in sr):
                    if times is not None:
                        item["qib_x"] = times
                elif sr == "1(a)" or "FOREIGN INSTITUTIONAL" in cat_name:
                    if bids is not None:
                        item["fii_bids"] = int(bids)
                elif sr == "1(b)" or "DOMESTIC FINANCIAL" in cat_name:
                    if bids is not None:
                        item["dii_bids"] = int(bids)
                elif sr == "1(c)" or "MUTUAL FUND" in cat_name:
                    if bids is not None:
                        item["mf_bids"] = int(bids)
                elif sr == "2" or (cat_name.startswith("NON INSTITUTIONAL") and "(" not in cat_name and "(" not in sr):
                    if times is not None:
                        item["nii_x"] = times
                elif sr == "3" or (cat_name.startswith("RETAIL") and "(" not in sr):
                    if times is not None:
                        item["retail_x"] = times

            info_rows = (detail.get("issueInfo") or {}).get("dataList") or []
            for info in info_rows:
                if not isinstance(info, dict):
                    continue
                title = str(info.get("title") or "").strip().lower()
                val = str(info.get("value") or "").strip()
                if not val:
                    continue
                if "minimum bid" in title or "bid lot" in title:
                    item["lot_size"] = val
                elif "issue size" in title:
                    item["issue_size_detail"] = val

            item["demand_verdict"] = self._compute_ipo_demand_verdict(
                item.get("subscription_x"), item.get("qib_x")
            )
        except Exception as e:
            logger.debug(f"NSE ipo-detail skip for {sym}: {e}")

    def fetch_open_and_upcoming_ipos(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Fetches live Open and Upcoming IPOs from NSE with strict 5s timeout,
        15m (Open) / 24h (Upcoming) caches, and stale-cache / empty-safe fallback.
        """
        now = time.time()
        open_cache = getattr(self, "_open_ipo_cache", None)
        upcoming_cache = getattr(self, "_upcoming_ipo_cache", None)

        need_open = force_refresh or not open_cache or (now - open_cache["_ts"]) > _OPEN_IPO_TTL_SECS
        need_upcoming = force_refresh or not upcoming_cache or (now - upcoming_cache["_ts"]) > _UPCOMING_IPO_TTL_SECS

        source_available = True
        if need_open or need_upcoming:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "application/json",
                "Referer": NSE_IPO_REFERER,
            }
            try:
                with httpx.Client(headers=headers, timeout=5.0, follow_redirects=True) as client:
                    client.get(NSE_IPO_REFERER)
                    if need_open:
                        r_open = client.get(NSE_IPO_CURRENT_URL)
                        if r_open.status_code == 200:
                            open_list = self._normalize_nse_ipo_rows(r_open.json())
                            for item in open_list:
                                if not self._is_ipo_bidding_closed(item.get("end_date", "")):
                                    self._enrich_open_ipo_with_detail(client, item)
                            open_cache = {"_ts": now, "data": open_list}
                            self._open_ipo_cache = open_cache
                        else:
                            source_available = False
                    if need_upcoming:
                        r_up = client.get(NSE_IPO_UPCOMING_URL)
                        if r_up.status_code == 200:
                            up_list = self._normalize_nse_ipo_rows(r_up.json())
                            upcoming_cache = {"_ts": now, "data": up_list}
                            self._upcoming_ipo_cache = upcoming_cache
                        else:
                            source_available = False
            except Exception as e:
                logger.warning(f"NSE Open/Upcoming IPO fetch fallback: {e}")
                source_available = False

        raw_open_data = open_cache["data"] if open_cache else []
        open_data = [
            item for item in raw_open_data
            if not self._is_ipo_bidding_closed(item.get("end_date", ""))
        ]
        upcoming_data = upcoming_cache["data"] if upcoming_cache else []

        return {
            "open": open_data,
            "upcoming": upcoming_data,
            "source_available": source_available or bool(open_data or upcoming_data),
            "fetched_at": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M:%S IST"),
            "run_mode": "Manual" if force_refresh else "Auto",
        }


ipo_tracker_service = IPOTrackerService()

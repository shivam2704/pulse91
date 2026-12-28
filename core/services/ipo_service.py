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
import threading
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
    _WEEKLY_CACHE_KEY = "ipo_weekly_1y_cache"
    _CACHE_VERSION = 4

    def __init__(self):
        self._core_symbols = set(market_data_engine.stock_meta.keys())
        self._master_cache: List[Dict[str, Any]] = []
        self._master_fetched_at: float = 0.0
        self._scan_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._weekly_1y_cache: Optional[Dict[str, Any]] = None
        self._refresh_lock = threading.Lock()
        self._refresh_in_progress: bool = False
        self._refresh_started_at: Optional[str] = None

    @staticmethod
    def _current_week_monday() -> str:
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today = datetime.datetime.now(ist_tz).date()
        return (today - datetime.timedelta(days=today.weekday())).isoformat()

    @staticmethod
    def _now_ist_str() -> str:
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        return datetime.datetime.now(ist_tz).strftime("%Y-%m-%d %H:%M:%S IST")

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

        def _eval_one(sym: str, include_live_fundamentals: bool = False) -> Optional[Dict[str, Any]]:
            try:
                res = confluence_engine.evaluate_stock(sym, include_live_fundamentals=include_live_fundamentals)
                ipo_info = meta_by_sym.get(sym, {})
                res["listing_date"] = ipo_info.get("listing_date")
                res["days_since_listing"] = ipo_info.get("days_since_listing")
                return res
            except Exception:
                return None
            finally:
                # Yield GIL briefly so Uvicorn's /api/v1/health stays responsive on 0.1 vCPU
                time.sleep(0.05)

        import gc
        symbols = [item["symbol"] for item in target_items]
        prepass: List[Dict[str, Any]] = []
        for idx, sym in enumerate(symbols):
            res = _eval_one(sym, include_live_fundamentals=False)
            if res is not None:
                prepass.append(res)
            if (idx + 1) % 25 == 0:
                gc.collect()

        # Pass 2: In Scoring v2, pass 1 skips Screener shareholding + fundamentals
        # (max ~59-62 even for strong leaders!). Re-evaluate the top candidates (>= 45,
        # capped at 60 to keep scan fast) with full live Screener data so table & detail match 100%.
        prepass.sort(key=lambda x: x.get("confluence_score") or 0.0, reverse=True)
        refine_syms = {
            r["symbol"] for r in prepass[:60]
            if r.get("scored", True) and (r.get("confluence_score") or 0.0) >= 45.0
        }
        evaluated: List[Dict[str, Any]] = []
        for idx, res in enumerate(prepass):
            sym = res.get("symbol")
            if sym in refine_syms:
                refined = _eval_one(sym, include_live_fundamentals=True)
                if refined is not None:
                    res = refined
            evaluated.append(res)
            if (idx + 1) % 25 == 0:
                gc.collect()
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

    def _load_weekly_cache(self) -> Optional[Dict[str, Any]]:
        """Loads the weekly 1Y IPO evaluation from RAM or Supabase L2 cache (even if from an older week)."""
        if isinstance(self._weekly_1y_cache, dict) and self._weekly_1y_cache.get("all_evaluated") is not None:
            return self._weekly_1y_cache
        try:
            from .supabase_service import supabase_service
            if supabase_service.is_active:
                l2 = supabase_service.get_market_cache(self._WEEKLY_CACHE_KEY, max_age_secs=30 * 86400)
                if isinstance(l2, dict) and l2.get("all_evaluated") is not None:
                    self._weekly_1y_cache = l2
                    return l2
        except Exception as e:
            logger.warning(f"Failed to load weekly IPO L2 cache: {e}")
        return None

    def trigger_background_scan(self, force_refresh: bool = False) -> bool:
        """Starts the weekly 1Y IPO scan in a background daemon thread (single-flight)."""
        with self._refresh_lock:
            if self._refresh_in_progress:
                return False
            self._refresh_in_progress = True
            self._refresh_started_at = self._now_ist_str()

        thread = threading.Thread(
            target=self._run_weekly_scan_worker,
            args=(force_refresh,),
            daemon=True,
            name="ipo-weekly-scan",
        )
        thread.start()
        return True

    def trigger_background_scan_if_new_week(self) -> bool:
        """Triggers the weekly IPO background scan if no cache exists for the current ISO Monday week."""
        cached = self._load_weekly_cache()
        week_monday = self._current_week_monday()
        if not cached or cached.get("week_monday") != week_monday or cached.get("cache_version") != self._CACHE_VERSION:
            return self.trigger_background_scan(force_refresh=False)
        return False

    def _run_weekly_scan_worker(self, force_refresh: bool = False) -> None:
        """Background worker that evaluates the full 1Y IPO pool once and persists to L1 RAM + L2 Supabase."""
        started_ts = time.time()
        try:
            week_monday = self._current_week_monday()
            logger.info(f"IPO weekly background scan started (week={week_monday}, force_refresh={force_refresh}, v={self._CACHE_VERSION}).")
            all_recent = self.fetch_recent_listings(days=365, force_refresh=force_refresh)
            all_evaluated = self._evaluate_symbols(all_recent)
            is_exhaustive = True

            # Last 7 days listed IPOs — unfiltered (all newly listed equities, regardless of score)
            recent_7d_raw = self.fetch_recent_listings(days=7, force_refresh=False)
            eval_by_sym: Dict[str, Dict[str, Any]] = {
                r["symbol"]: r for r in all_evaluated if r.get("symbol")
            }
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

            weekly_doc = {
                "cache_version": self._CACHE_VERSION,
                "week_monday": week_monday,
                "scanned_at": self._now_ist_str(),
                "run_mode": "Manual" if force_refresh else "Auto",
                "total_listed_1y": len(all_recent),
                "is_exhaustive": is_exhaustive,
                "all_evaluated": all_evaluated,
                "recently_listed_7d": recently_listed_7d,
            }
            self._weekly_1y_cache = weekly_doc
            contenders = sum(1 for r in all_evaluated if (r.get("confluence_score") or 0) >= 65.0)
            elapsed_s = round(time.time() - started_ts, 1)
            logger.info(f"IPO weekly background scan finished: evaluated={len(all_evaluated)}/{len(all_recent)}, contenders>=65={contenders}, recent_7d={len(recently_listed_7d)}, elapsed={elapsed_s}s.")
            try:
                from .supabase_service import supabase_service
                if supabase_service.is_active:
                    supabase_service.set_market_cache(self._WEEKLY_CACHE_KEY, weekly_doc)
            except Exception as e:
                logger.warning(f"Failed to persist weekly IPO L2 cache: {e}")
        except Exception as e:
            logger.error(f"Background weekly IPO scan failed: {e}")
        finally:
            with self._refresh_lock:
                self._refresh_in_progress = False
                self._refresh_started_at = None

    def get_recent_ipos_snapshot(self, days: int = 365, limit: int = 100, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Non-blocking IPO snapshot:
        - Never runs heavy stock evaluations on a live API call.
        - Serves the cached weekly 1Y evaluation sliced by `days` (so 30D ⊆ 90D ⊆ 6M ⊆ 1Y).
        - Triggers a background scan if `force_refresh=True` or if the current ISO Monday week is uncached.
        """
        cached = self._load_weekly_cache()
        week_monday = self._current_week_monday()

        if force_refresh:
            self.trigger_background_scan(force_refresh=True)
        elif not cached or cached.get("week_monday") != week_monday or cached.get("cache_version") != self._CACHE_VERSION:
            self.trigger_background_scan(force_refresh=False)

        with self._refresh_lock:
            is_refreshing = self._refresh_in_progress
            refresh_started_at = self._refresh_started_at

        if not cached:
            return {
                "days_window": days,
                "total_listed_in_window": 0,
                "evaluated_count": 0,
                "returned_count": 0,
                "is_exhaustive": False,
                "scanned_at": None,
                "run_mode": "Auto",
                "week_monday": None,
                "current_week_monday": week_monday,
                "is_refreshing": is_refreshing,
                "refresh_started_at": refresh_started_at,
                "summary": {
                    "strong_buy_count": 0,
                    "momentum_buy_count": 0,
                    "average_confluence_score": 0,
                },
                "rankings": [],
                "recently_listed_7d": [],
            }

        all_evaluated = cached.get("all_evaluated") or []
        if days < 365:
            window_eval = [
                r for r in all_evaluated
                if r.get("days_since_listing") is None or r.get("days_since_listing") <= days
            ]
        else:
            window_eval = list(all_evaluated)

        rankings = [r for r in window_eval if (r.get("confluence_score") or 0) >= 65.0][:limit]
        strong_buys = sum(1 for r in rankings if r.get("verdict") == "STRONG BUY")
        momentum_buys = sum(1 for r in rankings if r.get("verdict") == "MOMENTUM BUY")
        avg_score = round(sum((r.get("confluence_score") or 0) for r in rankings) / max(1, len(rankings)), 1)

        if self._master_cache:
            cutoff = datetime.date.today() - datetime.timedelta(days=days)
            total_listed_in_window = sum(1 for item in self._master_cache if item["listing_dt"] >= cutoff)
        else:
            total_listed_in_window = cached.get("total_listed_1y", len(window_eval)) if days >= 365 else len(window_eval)

        return {
            "days_window": days,
            "total_listed_in_window": total_listed_in_window,
            "evaluated_count": len(rankings),
            "returned_count": len(rankings),
            "is_exhaustive": bool(cached.get("is_exhaustive", False)),
            "scanned_at": cached.get("scanned_at"),
            "run_mode": cached.get("run_mode", "Auto"),
            "week_monday": cached.get("week_monday"),
            "current_week_monday": week_monday,
            "is_refreshing": is_refreshing,
            "refresh_started_at": refresh_started_at,
            "summary": {
                "strong_buy_count": strong_buys,
                "momentum_buy_count": momentum_buys,
                "average_confluence_score": avg_score,
            },
            "rankings": rankings,
            "recently_listed_7d": cached.get("recently_listed_7d") or [],
        }

    def patch_cached_symbol(self, evaluation: Dict[str, Any]) -> None:
        """Patches a single symbol in L1 RAM weekly cache when evaluated live (zero DB reads/writes)."""
        sym = (evaluation.get("symbol") or "").upper()
        if not sym or not isinstance(self._weekly_1y_cache, dict):
            return
        for list_key in ("all_evaluated", "recently_listed_7d"):
            items = self._weekly_1y_cache.get(list_key)
            if not isinstance(items, list):
                continue
            for idx, item in enumerate(items):
                if (item.get("symbol") or "").upper() == sym:
                    merged = {**evaluation}
                    if item.get("listing_date") is not None:
                        merged["listing_date"] = item["listing_date"]
                    if item.get("days_since_listing") is not None:
                        merged["days_since_listing"] = item["days_since_listing"]
                    items[idx] = merged
                    break

    def scan_recent_ipos(self, days: int = 365, limit: int = 45, force_refresh: bool = False) -> Dict[str, Any]:
        """Non-blocking alias returning the cached weekly IPO snapshot (and scheduling background refresh if needed)."""
        return self.get_recent_ipos_snapshot(days=days, limit=limit, force_refresh=force_refresh)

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

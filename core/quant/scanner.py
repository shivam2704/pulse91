"""
pulse91/backend/engines/index_scanner.py
On-Demand Index Constituents Scanner & Monday 08:00 AM Top 15 Master Scanner
"""

import datetime
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any
from ..services.market_data import market_data_engine, NSE_INDICES
from .confluence import confluence_engine

logger = logging.getLogger("pulse91.scanner")

class IndexScannerEngine:
    def __init__(self):
        self.market_data = market_data_engine
        self.confluence = confluence_engine
        self._cached_monday_picks: Dict[str, Any] = {}
        self._index_scan_cache: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _apply_cross_sectional_rs_rank(results: List[Dict[str, Any]]) -> None:
        """
        Computes true IBD-style cross-sectional RS percentile rank (1-99) across
        all evaluated stocks in the universe using `trend_template.ibd_rs_raw`,
        updating `rs_rank`, `c8_rs_rank_above_70`, and `is_stage_2_uptrend`.
        """
        scored_items = [
            (idx, r["trend_template"]["ibd_rs_raw"])
            for idx, r in enumerate(results)
            if r.get("scored", True)
            and isinstance((r.get("trend_template") or {}).get("ibd_rs_raw"), (int, float))
        ]
        n = len(scored_items)
        if n < 5:
            return
        scored_items.sort(key=lambda pair: pair[1])
        for rank_pos, (orig_idx, _) in enumerate(scored_items):
            pct_rank = int(max(1, min(99, round(((rank_pos + 1) / float(n)) * 99))))
            tt = results[orig_idx]["trend_template"]
            tt["rs_rank"] = pct_rank
            tt["rs_rank_source"] = "CROSS_SECTIONAL"
            cb = tt.get("criteria_breakdown")
            if isinstance(cb, dict):
                bars = int((results[orig_idx].get("quality_metrics") or {}).get("bars_count") or 0)
                cb["c8_rs_rank_above_70"] = bool(bars >= 60 and pct_rank >= 70)
                passed = sum(1 for v in cb.values() if v)
                tt["passed_criteria_count"] = f"{passed}/8"
                tt["is_stage_2_uptrend"] = bool(
                    tt.get("has_full_history")
                    and passed >= 7
                    and cb.get("c1_price_above_150_200")
                    and cb.get("c5_price_above_50")
                )
                tags = results[orig_idx].get("strategy_tags") or []
                if tt["is_stage_2_uptrend"] and "STAGE_2_UPTREND" not in tags:
                    tags.append("STAGE_2_UPTREND")
                elif not tt["is_stage_2_uptrend"] and "STAGE_2_UPTREND" in tags:
                    tags.remove("STAGE_2_UPTREND")
                results[orig_idx]["strategy_tags"] = tags

    def scan_index(self, index_key: str, limit: Any = None, force_refresh: bool = False) -> Dict[str, Any]:
        """
        On-demand scanner for any selected Indian stock index.
        Cached per IST date in RAM + Supabase `settings` (`index_scan_cache:{key}`)
        so server restarts do not trigger full re-scans unless `force_refresh=True`.
        """
        clean_key = index_key.upper().replace(" ", "_")
        if clean_key not in NSE_INDICES:
            clean_key = "NIFTY_50"

        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        now_ts = time.time()
        today_iso = datetime.datetime.now(ist_tz).date().isoformat()
        ttl_secs = 4 * 3600

        def _apply_limit(payload: Dict[str, Any]) -> Dict[str, Any]:
            if limit is not None and int(limit) > 0:
                return {
                    **payload,
                    "returned_count": min(int(limit), len(payload.get("rankings", []))),
                    "rankings": payload.get("rankings", [])[:int(limit)],
                }
            return payload

        if not force_refresh:
            ram_hit = self._index_scan_cache.get(clean_key)
            if (
                isinstance(ram_hit, dict)
                and (now_ts - float(ram_hit.get("scanned_ts") or 0)) < ttl_secs
                and ram_hit.get("rankings")
            ):
                return _apply_limit(ram_hit)
            try:
                from ..services.supabase_service import supabase_service
                if supabase_service.is_active:
                    db_hit = supabase_service.get_market_cache(f"index_scan_cache:{clean_key}")
                    if (
                        isinstance(db_hit, dict)
                        and (now_ts - float(db_hit.get("scanned_ts") or 0)) < ttl_secs
                        and db_hit.get("rankings")
                    ):
                        self._index_scan_cache[clean_key] = db_hit
                        return _apply_limit(db_hit)
            except Exception:
                pass

        index_info = NSE_INDICES[clean_key]
        symbols = market_data_engine.get_index_constituents(clean_key)

        def _safe_eval(sym: str):
            try:
                return self.confluence.evaluate_stock(sym)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = [r for r in executor.map(_safe_eval, symbols) if r is not None]

        # True cross-sectional IBD RS percentile rank across scanned index
        self._apply_cross_sectional_rs_rank(results)

        # Sort descending by Confluence Score
        results.sort(key=lambda x: x["confluence_score"], reverse=True)

        # Compute summary metrics across full index
        strong_buys = [r for r in results if r["verdict"] == "STRONG BUY"]
        momentum_buys = [r for r in results if r["verdict"] == "MOMENTUM BUY"]
        neutral = [r for r in results if "NEUTRAL" in r["verdict"]]
        avoid = [r for r in results if "AVOID" in r["verdict"]]

        avg_score = round(sum(r["confluence_score"] for r in results) / max(1, len(results)), 1)

        full_payload = {
            "index_key": clean_key,
            "index_name": index_info["name"],
            "description": index_info["description"],
            "scan_date": today_iso,
            "scanned_ts": now_ts,
            "scanned_at": datetime.datetime.now(ist_tz).strftime("%Y-%m-%d %H:%M:%S IST"),
            "run_mode": "Manual" if force_refresh else "Auto",
            "total_constituents": len(symbols),
            "returned_count": len(results),
            "summary": {
                "strong_buy_count": len(strong_buys),
                "momentum_buy_count": len(momentum_buys),
                "neutral_count": len(neutral),
                "avoid_count": len(avoid),
                "average_confluence_score": avg_score
            },
            "rankings": results
        }
        self._index_scan_cache[clean_key] = full_payload
        try:
            from ..services.supabase_service import supabase_service
            if supabase_service.is_active:
                supabase_service.set_market_cache(f"index_scan_cache:{clean_key}", full_payload)
        except Exception:
            pass

        return _apply_limit(full_payload)

    def run_monday_8am_scan(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Executes the Monday 08:00 AM Master Weekly Scan across Nifty 50,
        Nifty Next 50, and Nifty Midcap leaders. Cached weekly (ISO Week Monday)
        with Supabase DB backup; re-runs on-demand when force_refresh=True.
        """
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today = datetime.datetime.now(ist_tz).date()
        week_monday = (today - datetime.timedelta(days=today.weekday())).isoformat()

        if not force_refresh and self._cached_monday_picks.get("week_monday") == week_monday:
            return self._cached_monday_picks

        if not force_refresh:
            try:
                from ..services.supabase_service import supabase_service
                db_cached = supabase_service.get_market_cache("monday_weekly_cache")
                if isinstance(db_cached, dict) and db_cached.get("week_monday") == week_monday and db_cached.get("picks"):
                    self._cached_monday_picks = db_cached
                    return db_cached
            except Exception:
                pass

        universe_symbols = list(set(
            market_data_engine.get_index_constituents("NIFTY_50") +
            market_data_engine.get_index_constituents("NIFTY_NEXT_50")[:20] +
            market_data_engine.get_index_constituents("NIFTY_MIDCAP_100")[:15]
        ))

        def _safe_eval(sym: str):
            try:
                return self.confluence.evaluate_stock(sym)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            candidates_eval = [r for r in executor.map(_safe_eval, universe_symbols) if r is not None]

        # True cross-sectional IBD RS percentile rank across master universe
        self._apply_cross_sectional_rs_rank(candidates_eval)

        all_candidates = [res for res in candidates_eval if res["confluence_score"] >= 65.0]

        # Sort descending by Confluence Score
        all_candidates.sort(key=lambda x: x["confluence_score"], reverse=True)

        # Select Top 15
        top_15 = all_candidates[:15]

        # Annotate with weekly rank badges (1 to 15)
        for idx, item in enumerate(top_15):
            item["weekly_rank"] = idx + 1

        sectors_count: Dict[str, int] = {}
        for item in top_15:
            sec = item["sector"]
            sectors_count[sec] = sectors_count.get(sec, 0) + 1

        top_sectors = sorted(sectors_count.items(), key=lambda x: x[1], reverse=True)

        response = {
            "title": "Pulse91 Monday 08:00 AM Master Weekly Watchlist",
            "scan_timestamp": datetime.datetime.now(ist_tz).strftime("%Y-%m-%d %H:%M:%S IST"),
            "run_mode": "Manual" if force_refresh else "Auto",
            "scan_date": today.isoformat(),
            "week_monday": week_monday,
            "target_trading_week": f"Week of {today.strftime('%d %b %Y')}",
            "universe_size": len(universe_symbols),
            "picks_count": len(top_15),
            "top_outperforming_sectors": [f"{s[0]} ({s[1]} picks)" for s in top_sectors[:3]],
            "picks": top_15
        }

        self._cached_monday_picks = response
        logger.info(f"Monday weekly scan completed: week={week_monday}, universe={len(universe_symbols)}, picks={len(top_15)}, mode={response['run_mode']}.")
        try:
            from ..services.supabase_service import supabase_service
            if supabase_service.is_active:
                supabase_service.set_market_cache("monday_weekly_cache", response)
        except Exception:
            pass
        try:
            from ..services.track_record_service import track_record_service
            track_record_service.record_weekly_snapshot(response)
        except Exception:
            pass
        return response

    def get_available_indices(self) -> List[Dict[str, Any]]:
        return [
            {"key": k, "name": v["name"], "description": v["description"], "count": len(v["symbols"])}
            for k, v in market_data_engine.indices.items()
        ]

# Global singleton
index_scanner_engine = IndexScannerEngine()

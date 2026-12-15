"""
pulse91/backend/engines/index_scanner.py
On-Demand Index Constituents Scanner & Monday 08:00 AM Top 15 Master Scanner
"""

import datetime
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Any
from ..services.market_data import market_data_engine, NSE_INDICES
from .confluence import confluence_engine

class IndexScannerEngine:
    def __init__(self):
        self.market_data = market_data_engine
        self.confluence = confluence_engine
        self._cached_monday_picks: Dict[str, Any] = {}

    def scan_index(self, index_key: str, limit: Any = None) -> Dict[str, Any]:
        """
        On-demand scanner for any selected Indian stock index.
        Runs full 5-Pillar Confluence assessment on each constituent.
        Supports optional `limit` parameter (e.g. limit=15) to return Top N ranked setups.
        """
        clean_key = index_key.upper().replace(" ", "_")
        if clean_key not in NSE_INDICES:
            clean_key = "NIFTY_50"

        index_info = NSE_INDICES[clean_key]
        symbols = market_data_engine.get_index_constituents(clean_key)

        def _safe_eval(sym: str):
            try:
                return self.confluence.evaluate_stock(sym)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=12) as executor:
            results = [r for r in executor.map(_safe_eval, symbols) if r is not None]

        # Sort descending by Confluence Score
        results.sort(key=lambda x: x["confluence_score"], reverse=True)

        # Compute summary metrics across full index
        strong_buys = [r for r in results if r["verdict"] == "STRONG BUY"]
        momentum_buys = [r for r in results if r["verdict"] == "MOMENTUM BUY"]
        neutral = [r for r in results if "NEUTRAL" in r["verdict"]]
        avoid = [r for r in results if "AVOID" in r["verdict"]]

        avg_score = round(sum(r["confluence_score"] for r in results) / max(1, len(results)), 1)

        # Apply limit if requested (e.g. Top 15)
        returned_results = results
        if limit is not None and int(limit) > 0:
            returned_results = results[:int(limit)]

        return {
            "index_key": clean_key,
            "index_name": index_info["name"],
            "description": index_info["description"],
            "scanned_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            "total_constituents": len(symbols),
            "returned_count": len(returned_results),
            "summary": {
                "strong_buy_count": len(strong_buys),
                "momentum_buy_count": len(momentum_buys),
                "neutral_count": len(neutral),
                "avoid_count": len(avoid),
                "average_confluence_score": avg_score
            },
            "rankings": returned_results
        }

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
                db_cached = supabase_service.get_setting("monday_weekly_cache")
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

        with ThreadPoolExecutor(max_workers=12) as executor:
            candidates_eval = [r for r in executor.map(_safe_eval, universe_symbols) if r is not None]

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
            "scan_timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            "scan_date": today.isoformat(),
            "week_monday": week_monday,
            "target_trading_week": f"Week of {today.strftime('%d %b %Y')}",
            "universe_size": len(universe_symbols),
            "picks_count": len(top_15),
            "top_outperforming_sectors": [f"{s[0]} ({s[1]} picks)" for s in top_sectors[:3]],
            "picks": top_15
        }

        self._cached_monday_picks = response
        try:
            from ..services.supabase_service import supabase_service
            if supabase_service.is_active:
                supabase_service.set_setting("monday_weekly_cache", response)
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

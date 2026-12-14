"""
pulse91/core/services/track_record_service.py
Persists weekly Monday 08:00 AM Top 15 snapshots (keyed by ISO Week Monday for holiday resilience)
and evaluates basket performance vs NIFTY 50 benchmark.
"""

import datetime
import time
import logging
from typing import Any, Dict, List
from .supabase_service import supabase_service
from .market_data import market_data_engine

logger = logging.getLogger("pulse91.track_record")


class MondayTrackRecordService:
    def __init__(self):
        self._memory_snapshots: Dict[str, Dict[str, Any]] = {}
        self._eval_cache: Dict[str, Any] = {"_ts": 0.0, "data": None}

    @staticmethod
    def _current_week_monday() -> datetime.date:
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today = datetime.datetime.now(ist_tz).date()
        return today - datetime.timedelta(days=today.weekday())

    def record_weekly_snapshot(self, scan_response: Dict[str, Any]) -> None:
        """
        Records the first scan of each trading week (keyed by ISO Monday date)
        so Monday entry prices remain immutable throughout the week.
        """
        picks = scan_response.get("picks") or []
        if not picks:
            return

        week_monday = self._current_week_monday()
        scan_date_str = week_monday.isoformat()
        week_label = f"Week of {week_monday.strftime('%d %b %Y')}"

        nifty_data = market_data_engine.get_market_regime()
        nifty_ltp = float((nifty_data or {}).get("nifty_ltp") or 0.0)
        if nifty_ltp <= 0:
            return

        compact_picks = []
        for p in picks[:15]:
            ltp = float(p.get("ltp") or 0.0)
            if ltp <= 0:
                continue
            tp = p.get("trade_plan") or {}
            compact_picks.append({
                "symbol": p["symbol"],
                "sector": p.get("sector") or "Equities",
                "entry_price": round(ltp, 2),
                "confluence_score": round(float(p.get("confluence_score") or 0.0), 1),
                "target_1": float(tp.get("target_1_price") or round(ltp * 1.06, 2)),
                "stop_loss": float(tp.get("stop_loss_price") or round(ltp * 0.96, 2)),
            })

        if not compact_picks:
            return

        if scan_date_str not in self._memory_snapshots:
            self._memory_snapshots[scan_date_str] = {
                "scan_date": scan_date_str,
                "week_label": week_label,
                "nifty_entry_ltp": round(nifty_ltp, 2),
                "picks": compact_picks,
            }

        if supabase_service.is_active:
            try:
                existing = (
                    supabase_service.client.table("monday_snapshots")
                    .select("scan_date")
                    .eq("scan_date", scan_date_str)
                    .limit(1)
                    .execute()
                )
                if not existing.data:
                    supabase_service.client.table("monday_snapshots").insert({
                        "scan_date": scan_date_str,
                        "week_label": week_label,
                        "nifty_entry_ltp": round(nifty_ltp, 2),
                        "picks": compact_picks,
                    }).execute()
            except Exception as e:
                logger.warning(f"Monday snapshot persistence note: {e}")
                try:
                    existing_map = supabase_service.get_setting("monday_snapshots_fallback")
                    snaps = existing_map if isinstance(existing_map, dict) else {}
                    if scan_date_str not in snaps:
                        snaps[scan_date_str] = {
                            "scan_date": scan_date_str,
                            "week_label": week_label,
                            "nifty_entry_ltp": round(nifty_ltp, 2),
                            "picks": compact_picks,
                        }
                        supabase_service.set_setting("monday_snapshots_fallback", snaps)
                except Exception:
                    pass

    def get_track_record(self, weeks: int = 8) -> Dict[str, Any]:
        """Evaluates stored weekly snapshots against live/latest LTP and NIFTY 50."""
        now = time.time()
        if self._eval_cache["data"] and (now - self._eval_cache["_ts"]) < 1800:
            return self._eval_cache["data"]

        rows: List[Dict[str, Any]] = []
        if supabase_service.is_active:
            try:
                res = (
                    supabase_service.client.table("monday_snapshots")
                    .select("*")
                    .order("scan_date", desc=True)
                    .limit(max(1, min(weeks, 26)))
                    .execute()
                )
                rows = res.data or []
            except Exception as e:
                logger.warning(f"Monday snapshot fetch note: {e}")
                saved_map = supabase_service.get_setting("monday_snapshots_fallback")
                if isinstance(saved_map, dict):
                    rows = sorted(saved_map.values(), key=lambda x: x["scan_date"], reverse=True)[:weeks]

        if not rows and self._memory_snapshots:
            rows = sorted(self._memory_snapshots.values(), key=lambda x: x["scan_date"], reverse=True)[:weeks]

        current_nifty = float((market_data_engine.get_market_regime() or {}).get("nifty_ltp") or 0.0)

        evaluated_weeks = []
        for row in rows:
            nifty_entry = float(row.get("nifty_entry_ltp") or 0.0)
            nifty_ret = round(((current_nifty - nifty_entry) / nifty_entry) * 100.0, 2) if nifty_entry > 0 and current_nifty > 0 else 0.0

            picks_eval = []
            returns = []
            winners = 0
            target_hits = 0

            for p in row.get("picks") or []:
                sym = p.get("symbol")
                entry = float(p.get("entry_price") or 0.0)
                if not sym or entry <= 0:
                    continue
                cur = float(market_data_engine.get_live_price(sym) or entry)
                ret_pct = round(((cur - entry) / entry) * 100.0, 2)
                returns.append(ret_pct)
                if ret_pct > 0:
                    winners += 1
                t1 = float(p.get("target_1") or 0.0)
                sl = float(p.get("stop_loss") or 0.0)
                if t1 > 0 and cur >= t1:
                    status = "HIT TARGET"
                    target_hits += 1
                elif sl > 0 and cur <= sl:
                    status = "STOPPED OUT"
                elif ret_pct > 0:
                    status = "GAINING"
                else:
                    status = "NEGATIVE"

                picks_eval.append({
                    "symbol": sym,
                    "sector": p.get("sector"),
                    "entry_price": entry,
                    "current_price": round(cur, 2),
                    "confluence_score": p.get("confluence_score"),
                    "return_pct": ret_pct,
                    "status": status,
                })

            basket_ret = round(sum(returns) / len(returns), 2) if returns else 0.0
            alpha_pct = round(basket_ret - nifty_ret, 2)

            evaluated_weeks.append({
                "scan_date": str(row.get("scan_date")),
                "week_label": row.get("week_label"),
                "nifty_entry_ltp": nifty_entry,
                "nifty_current_ltp": round(current_nifty, 2),
                "nifty_return_pct": nifty_ret,
                "basket_return_pct": basket_ret,
                "alpha_pct": alpha_pct,
                "winners_count": winners,
                "total_picks": len(picks_eval),
                "target_hits": target_hits,
                "picks": picks_eval,
            })

        avg_alpha = (
            round(sum(w["alpha_pct"] for w in evaluated_weeks) / len(evaluated_weeks), 2)
            if evaluated_weeks else None
        )
        avg_basket_ret = (
            round(sum(w["basket_return_pct"] for w in evaluated_weeks) / len(evaluated_weeks), 2)
            if evaluated_weeks else None
        )

        payload = {
            "weeks_tracked": len(evaluated_weeks),
            "avg_weekly_alpha_pct": avg_alpha,
            "avg_basket_return_pct": avg_basket_ret,
            "weeks": evaluated_weeks,
        }
        self._eval_cache = {"_ts": now, "data": payload}
        return payload


track_record_service = MondayTrackRecordService()

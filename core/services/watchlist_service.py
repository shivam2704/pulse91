"""
pulse91/core/services/watchlist_service.py
Per-user Personal Watchlist & Smart Telegram Alert Evaluator (Pivot Breakout + Confluence >= 80).
Strictly isolated by account_id with 24h per-trigger cooldown.
"""

import asyncio
import datetime
import logging
from typing import Any, Dict, List
from .supabase_service import supabase_service
from .market_data import market_data_engine, is_nse_market_open

logger = logging.getLogger("pulse91.watchlist")
MAX_WATCHLIST_PER_USER = 30
ALERT_COOLDOWN_SECONDS = 24 * 3600


class WatchlistService:
    def __init__(self):
        self._memory_store: Dict[str, Dict[str, Dict[str, Any]]] = {}

    def list_watchlist(self, account_id: str, enrich: bool = True) -> List[Dict[str, Any]]:
        if not account_id or account_id.startswith("GUEST_"):
            return []

        rows: List[Dict[str, Any]] = []
        if supabase_service.is_active:
            try:
                res = (
                    supabase_service.client.table("watchlist")
                    .select("*")
                    .eq("account_id", account_id)
                    .order("created_at", desc=True)
                    .execute()
                )
                rows = res.data or []
            except Exception as e:
                logger.warning(f"Supabase watchlist fetch note: {e}")
                # Fallback to existing settings table if 002 migration hasn't been applied yet
                saved = supabase_service.get_setting(f"watchlist:{account_id}")
                if isinstance(saved, list):
                    rows = saved

        if not rows and account_id in self._memory_store:
            rows = list(self._memory_store[account_id].values())

        if not enrich:
            return rows

        enriched = []
        for r in rows:
            sym = str(r.get("symbol") or "").upper()
            if not sym:
                continue
            ltp = market_data_engine.get_live_price(sym)
            enriched.append({
                "symbol": sym,
                "alert_on_pivot": bool(r.get("alert_on_pivot", True)),
                "alert_on_score": bool(r.get("alert_on_score", True)),
                "min_score": float(r.get("min_score") or 80.0),
                "ltp": round(float(ltp), 2) if ltp else None,
                "created_at": str(r.get("created_at") or ""),
            })
        return enriched

    def add_symbol(
        self,
        account_id: str,
        symbol: str,
        alert_on_pivot: bool = True,
        alert_on_score: bool = True,
        min_score: float = 80.0,
    ) -> Dict[str, Any]:
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        if not sym or len(sym) > 20:
            raise ValueError("Invalid NSE symbol.")

        current = self.list_watchlist(account_id, enrich=False)
        existing_syms = {str(r.get("symbol") or "").upper() for r in current}
        if sym not in existing_syms and len(existing_syms) >= MAX_WATCHLIST_PER_USER:
            raise ValueError(f"Watchlist limit reached ({MAX_WATCHLIST_PER_USER} symbols max).")

        item = {
            "account_id": account_id,
            "symbol": sym,
            "alert_on_pivot": bool(alert_on_pivot),
            "alert_on_score": bool(alert_on_score),
            "min_score": max(50.0, min(99.0, float(min_score))),
        }

        self._memory_store.setdefault(account_id, {})[sym] = {
            **item,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

        if supabase_service.is_active:
            try:
                supabase_service.client.table("watchlist").upsert(
                    item, on_conflict="account_id,symbol"
                ).execute()
            except Exception as e:
                logger.warning(f"Supabase watchlist upsert note: {e}")
                try:
                    existing_list = supabase_service.get_setting(f"watchlist:{account_id}")
                    items_list = existing_list if isinstance(existing_list, list) else []
                    items_list = [x for x in items_list if str(x.get("symbol") or "").upper() != sym]
                    items_list.insert(0, {**item, "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
                    supabase_service.set_setting(f"watchlist:{account_id}", items_list)
                except Exception:
                    pass

        return item

    def remove_symbol(self, account_id: str, symbol: str) -> bool:
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        if account_id in self._memory_store:
            self._memory_store[account_id].pop(sym, None)

        if supabase_service.is_active:
            try:
                (
                    supabase_service.client.table("watchlist")
                    .delete()
                    .eq("account_id", account_id)
                    .eq("symbol", sym)
                    .execute()
                )
            except Exception as e:
                logger.warning(f"Supabase watchlist delete note: {e}")
                try:
                    existing_list = supabase_service.get_setting(f"watchlist:{account_id}")
                    if isinstance(existing_list, list):
                        filtered = [x for x in existing_list if str(x.get("symbol") or "").upper() != sym]
                        supabase_service.set_setting(f"watchlist:{account_id}", filtered)
                except Exception:
                    pass
        return True

    @staticmethod
    def _cooldown_passed(iso_ts: Any) -> bool:
        if not iso_ts:
            return True
        try:
            dt = datetime.datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
            now = datetime.datetime.now(datetime.timezone.utc)
            return (now - dt).total_seconds() >= ALERT_COOLDOWN_SECONDS
        except Exception:
            return True

    def evaluate_watchlist_alerts(self) -> int:
        """
        Evaluates all unique watchlisted symbols once during NSE market hours
        and dispatches Telegram alerts with 24h cooldown per (account_id, symbol, trigger).
        """
        if not is_nse_market_open():
            return 0

        rows: List[Dict[str, Any]] = []
        using_settings_fallback = False
        if supabase_service.is_active:
            try:
                res = supabase_service.client.table("watchlist").select("*").execute()
                rows = res.data or []
            except Exception as e:
                logger.warning(f"Watchlist alert scan fetch error: {e}")
                using_settings_fallback = True
                try:
                    s_res = supabase_service.client.table("settings").select("key,value").like("key", "watchlist:%").execute()
                    for s_row in (s_res.data or []):
                        val = s_row.get("value")
                        if isinstance(val, list):
                            rows.extend(val)
                except Exception:
                    pass

        if not rows:
            for user_map in self._memory_store.values():
                rows.extend(user_map.values())

        if not rows:
            return 0

        from ..quant import confluence_engine
        from .alerts import whatsapp_alerter

        unique_symbols = sorted({str(r.get("symbol") or "").upper() for r in rows if r.get("symbol")})
        eval_by_sym: Dict[str, Dict[str, Any]] = {}
        for sym in unique_symbols:
            try:
                eval_by_sym[sym] = confluence_engine.evaluate_stock(sym)
            except Exception:
                continue

        sent_count = 0
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        for row in rows:
            acc_id = row.get("account_id")
            sym = str(row.get("symbol") or "").upper()
            ev = eval_by_sym.get(sym)
            if not acc_id or not ev:
                continue

            ltp = float(ev.get("ltp") or 0.0)
            score = float(ev.get("confluence_score") or 0.0)
            pivot = float(((ev.get("minervini_vcp") or {}).get("pivot_buy_point")) or 0.0)
            min_score = float(row.get("min_score") or 80.0)

            triggers = []
            updates: Dict[str, Any] = {}

            if row.get("alert_on_pivot", True) and pivot > 0 and ltp >= pivot and self._cooldown_passed(row.get("last_pivot_alert_at")):
                triggers.append(f"VCP Pivot Breakout (LTP ₹{ltp:,.2f} ≥ Pivot ₹{pivot:,.2f})")
                updates["last_pivot_alert_at"] = now_iso
                row["last_pivot_alert_at"] = now_iso

            if row.get("alert_on_score", True) and score >= min_score and self._cooldown_passed(row.get("last_score_alert_at")):
                triggers.append(f"High Confluence ({score}/100 ≥ {min_score})")
                updates["last_score_alert_at"] = now_iso
                row["last_score_alert_at"] = now_iso

            if not triggers:
                continue

            msg = (
                f"⭐ *PULSE91 WATCHLIST ALERT*\n"
                f"📌 *{sym}* — ₹{ltp:,.2f} ({ev.get('verdict', 'WATCH')})\n"
                f"⚡ Trigger: {', '.join(triggers)}\n"
                f"📊 Score: {score}/100"
            )
            try:
                loop = asyncio.new_event_loop()
                try:
                    ok = loop.run_until_complete(whatsapp_alerter.dispatch_telegram(msg, account_id=acc_id))
                finally:
                    loop.close()
                if ok:
                    sent_count += 1
                    if supabase_service.is_active and row.get("id"):
                        supabase_service.client.table("watchlist").update(updates).eq("id", row["id"]).execute()
                    elif supabase_service.is_active and using_settings_fallback:
                        try:
                            acc_items = supabase_service.get_setting(f"watchlist:{acc_id}")
                            if isinstance(acc_items, list):
                                for item in acc_items:
                                    if str(item.get("symbol") or "").upper() == sym:
                                        item.update(updates)
                                supabase_service.set_setting(f"watchlist:{acc_id}", acc_items)
                        except Exception:
                            pass
            except Exception as e:
                logger.warning(f"Watchlist Telegram dispatch error for {acc_id}/{sym}: {e}")

        return sent_count


watchlist_service = WatchlistService()

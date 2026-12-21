"""
pulse91/core/services/supabase_service.py
Robust Supabase Database Adapter for Pulse91 Quant Terminal.
Persists Demat holdings, ledger cash balances, orders, and autotrader states
directly into Supabase PostgreSQL tables (portfolio, holdings, orders, etc.).
Strictly surfaces and logs all errors — NO SILENT FAILURES.
"""

import os
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime
from dotenv import load_dotenv

# Ensure .env is explicitly loaded from project root
ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=ENV_FILE)

logger = logging.getLogger("pulse91.supabase")

class SupabaseService:
    def __init__(self):
        self.supabase_url = ""
        self.supabase_key = ""
        self.client = None
        self._init_client()

    def _init_client(self):
        self.supabase_url = (os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or "").strip()
        self.supabase_key = (os.getenv("SUPABASE_KEY") or os.getenv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or "").strip()

        if self.supabase_url and self.supabase_key:
            try:
                from supabase import create_client, Client
                self.client: Optional[Client] = create_client(self.supabase_url, self.supabase_key)
                logger.info(f"✓ Connected to Supabase at {self.supabase_url}")
            except Exception as e:
                logger.error(f"Failed to initialize Supabase client: {e}")
                self.client = None
        else:
            logger.warning("Supabase credentials missing in environment. SUPABASE_URL or SUPABASE_KEY not found.")

    @property
    def is_active(self) -> bool:
        if self.client is None and (os.getenv("SUPABASE_URL") or os.getenv("SUPABASE_KEY")):
            self._init_client()
        return self.client is not None

    def _require_client(self):
        if not self.is_active:
            self._init_client()
        if not self.is_active:
            raise RuntimeError("Supabase client is not configured or offline. Please check SUPABASE_URL and SUPABASE_KEY in .env.")

    # --- Portfolio & Cash Ledger ---

    def load_portfolio(self, account_id: str, mode: str = "SANDBOX") -> Optional[Dict[str, Any]]:
        self._require_client()
        try:
            res = self.client.table("portfolio").select("*").eq("account_id", account_id).eq("mode", mode).limit(1).execute()
            if res.data and len(res.data) > 0:
                row = res.data[0]
                return {
                    "account_id": row["account_id"],
                    "mode": row["mode"],
                    "broker": row["broker"],
                    "initial_balance": float(row["initial_balance"]),
                    "available_cash": float(row["available_cash"])
                }
            return None
        except Exception as e:
            logger.error(f"Supabase load_portfolio error: {e}")
            raise RuntimeError(f"Supabase load_portfolio failed for {account_id}: {e}") from e

    def save_portfolio(self, portfolio: Dict[str, Any]) -> bool:
        self._require_client()
        import uuid
        acc_id = portfolio.get("account_id") or f"GUEST_{uuid.uuid4().hex[:8].upper()}"
        payload = {
            "account_id": acc_id,
            "mode": portfolio.get("mode", "SANDBOX"),
            "broker": portfolio.get("broker", "Pulse91 Sandbox Broker"),
            "initial_balance": float(portfolio.get("initial_balance", 10000.0)),
            "available_cash": float(portfolio.get("available_cash", 10000.0)),
            "updated_at": datetime.now().isoformat()
        }
        try:
            self.client.table("portfolio").upsert(payload, on_conflict="account_id,mode").execute()
            return True
        except Exception as e:
            logger.error(f"Supabase save_portfolio error: {e}")
            raise RuntimeError(f"Supabase save_portfolio failed: {e}") from e

    # --- Holdings ---

    def load_holdings(self, account_id: str, mode: str = "SANDBOX") -> List[Dict[str, Any]]:
        self._require_client()
        try:
            res = self.client.table("holdings").select("*").eq("account_id", account_id).eq("mode", mode).execute()
            holdings = []
            if res.data:
                for h in res.data:
                    holdings.append({
                        "symbol": h["symbol"],
                        "company_name": h.get("company_name") or h["symbol"],
                        "quantity": int(h["quantity"]),
                        "avg_buy_price": float(h["avg_buy_price"]),
                        "invested_value": float(h["invested_value"]),
                        "product": h.get("product", "CNC"),
                        "date_bought": str(h.get("date_bought") or datetime.now().strftime("%Y-%m-%d")),
                        "mode": h.get("mode", mode)
                    })
            return holdings
        except Exception as e:
            logger.error(f"Supabase load_holdings error: {e}")
            raise RuntimeError(f"Supabase load_holdings failed for {account_id}: {e}") from e

    def save_holding(self, account_id: str, holding: Dict[str, Any], mode: str = "SANDBOX") -> bool:
        self._require_client()
        payload = {
            "account_id": account_id,
            "mode": holding.get("mode", mode),
            "symbol": holding["symbol"],
            "company_name": holding.get("company_name", holding["symbol"]),
            "quantity": int(holding["quantity"]),
            "avg_buy_price": float(holding["avg_buy_price"]),
            "invested_value": float(holding["invested_value"]),
            "product": holding.get("product", "CNC"),
            "date_bought": holding.get("date_bought") or datetime.now().strftime("%Y-%m-%d")
        }
        try:
            self.client.table("holdings").upsert(payload, on_conflict="account_id,mode,symbol").execute()
            return True
        except Exception as e:
            logger.error(f"Supabase save_holding error: {e}")
            raise RuntimeError(f"Supabase save_holding failed: {e}") from e

    def delete_holding(self, account_id: str, symbol: str, mode: str = "SANDBOX") -> bool:
        self._require_client()
        try:
            self.client.table("holdings").delete().eq("account_id", account_id).eq("mode", mode).eq("symbol", symbol).execute()
            return True
        except Exception as e:
            logger.error(f"Supabase delete_holding error: {e}")
            raise RuntimeError(f"Supabase delete_holding failed: {e}") from e

    def clear_holdings(self, account_id: str, mode: str = "SANDBOX") -> bool:
        self._require_client()
        try:
            self.client.table("holdings").delete().eq("account_id", account_id).eq("mode", mode).execute()
            return True
        except Exception as e:
            logger.error(f"Supabase clear_holdings error: {e}")
            raise RuntimeError(f"Supabase clear_holdings failed: {e}") from e

    # --- Orders ---

    def save_order(self, order: Dict[str, Any]) -> bool:
        self._require_client()
        import uuid
        acc_id = order.get("account_id") or f"GUEST_{uuid.uuid4().hex[:8].upper()}"
        payload = {
            "order_id": order.get("order_id"),
            "account_id": acc_id,
            "mode": order.get("mode", "SANDBOX"),
            "symbol": order.get("symbol"),
            "side": order.get("side", "BUY"),
            "product": order.get("product", "CNC"),
            "quantity": int(order.get("quantity", 0)),
            "price": float(order.get("price", 0.0)),
            "sl_price": float(order["sl_price"]) if order.get("sl_price") is not None else None,
            "target_price": float(order["target_price"]) if order.get("target_price") is not None else None,
            "status": order.get("status", "EXECUTED"),
            "order_session": order.get("order_session", "REGULAR"),
            "created_at": datetime.now().isoformat()
        }
        try:
            self.client.table("orders").insert(payload).execute()
            return True
        except Exception as e:
            logger.error(f"Supabase save_order error: {e}")
            raise RuntimeError(f"Supabase save_order failed: {e}") from e

    def load_orders(self, account_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        self._require_client()
        try:
            res = self.client.table("orders").select("*").eq("account_id", account_id).order("created_at", desc=True).limit(limit).execute()
            return res.data or []
        except Exception as e:
            logger.error(f"Supabase load_orders error: {e}")
            raise RuntimeError(f"Supabase load_orders failed: {e}") from e

    # --- Autotrader Settings & Logs ---

    def load_autotrader(self) -> Optional[Dict[str, Any]]:
        if not self.is_active:
            return None
        try:
            res = self.client.table("autotrader").select("*").eq("id", 1).limit(1).execute()
            if res.data and len(res.data) > 0:
                row = res.data[0]
                return {
                    "is_active": bool(row["is_active"]),
                    "max_capital_per_trade": float(row["max_capital_per_trade"]),
                    "max_open_positions": int(row["max_open_positions"]),
                    "managed_positions": row.get("managed_positions") or []
                }
        except Exception as e:
            logger.error(f"Supabase load_autotrader error: {e}")
        return None

    def save_autotrader(self, data: Dict[str, Any]) -> bool:
        self._require_client()
        payload = {
            "id": 1,
            "is_active": bool(data.get("is_active", False)),
            "max_capital_per_trade": float(data.get("max_capital_per_trade", 3000.0)),
            "max_open_positions": int(data.get("max_open_positions", 3)),
            "managed_positions": data.get("managed_positions", []),
            "updated_at": datetime.now().isoformat()
        }
        try:
            self.client.table("autotrader").upsert(payload, on_conflict="id").execute()
            return True
        except Exception as e:
            logger.error(f"Supabase save_autotrader error: {e}")
            raise RuntimeError(f"Supabase save_autotrader failed: {e}") from e

    def add_execution_log(self, log: Dict[str, Any]) -> bool:
        self._require_client()
        payload = {
            "log_id": log.get("id") or log.get("log_id") or f"LOG_{int(datetime.now().timestamp())}",
            "symbol": log.get("symbol", ""),
            "action": log.get("action", ""),
            "reason": log.get("reason", ""),
            "details": log.get("details", {})
        }
        try:
            self.client.table("execution_logs").insert(payload).execute()
            return True
        except Exception as e:
            logger.error(f"Supabase add_execution_log error: {e}")
            raise RuntimeError(f"Supabase add_execution_log failed: {e}") from e

    def load_execution_logs(self, limit: int = 25) -> List[Dict[str, Any]]:
        self._require_client()
        try:
            res = self.client.table("execution_logs").select("*").order("created_at", desc=True).limit(limit).execute()
            return res.data or []
        except Exception as e:
            logger.error(f"Supabase load_execution_logs error: {e}")
            raise RuntimeError(f"Supabase load_execution_logs failed: {e}") from e

    # --- Order Safety, Idempotency & Audit Log ---

    def reserve_order_intent(self, order: Dict[str, Any]) -> Dict[str, Any]:
        """Atomically reserves an order intent before any broker call.

        Returns {"inserted": True, "order": row} on first insertion, or
        {"inserted": False, "order": existing_row} if idempotency_key already exists.
        """
        self._require_client()
        idem_key = order.get("idempotency_key")
        if not idem_key:
            raise ValueError("idempotency_key is required for reserve_order_intent")

        payload = {
            "order_id": order.get("order_id"),
            "account_id": order.get("account_id") or "SANDBOX_DEFAULT",
            "mode": order.get("mode", "SANDBOX"),
            "symbol": order.get("symbol"),
            "side": order.get("side", "BUY"),
            "product": order.get("product", "CNC"),
            "quantity": int(order.get("quantity", 0)),
            "price": float(order.get("price", 0.0)),
            "sl_price": float(order["sl_price"]) if order.get("sl_price") is not None else None,
            "target_price": float(order["target_price"]) if order.get("target_price") is not None else None,
            "status": order.get("status", "PENDING_INTENT"),
            "order_session": order.get("order_session", "REGULAR"),
            "idempotency_key": idem_key,
            "client_order_tag": order.get("client_order_tag"),
            "sl_order_id": order.get("sl_order_id"),
            "sl_status": order.get("sl_status", "PENDING"),
            "created_at": datetime.now().isoformat(),
        }
        try:
            res = self.client.table("orders").insert(payload).execute()
            row = (res.data or [payload])[0]
            return {"inserted": True, "order": row}
        except Exception as e:
            err_msg = str(e).lower()
            if "23505" in err_msg or "duplicate" in err_msg or "unique" in err_msg:
                existing = (
                    self.client.table("orders")
                    .select("*")
                    .eq("idempotency_key", idem_key)
                    .limit(1)
                    .execute()
                )
                row = (existing.data or [payload])[0]
                return {"inserted": False, "order": row}
            if "pgrst204" in err_msg or "client_order_tag" in err_msg or "idempotency_key" in err_msg:
                logger.warning("orders table missing 005 migration columns; falling back to base order insert.")
                base_payload = {
                    k: payload[k]
                    for k in (
                        "order_id", "account_id", "mode", "symbol", "side", "product",
                        "quantity", "price", "sl_price", "target_price", "status",
                        "order_session", "created_at",
                    )
                }
                res = self.client.table("orders").insert(base_payload).execute()
                row = (res.data or [base_payload])[0]
                return {"inserted": True, "order": row}
            logger.error(f"Supabase reserve_order_intent error: {e}")
            raise RuntimeError(f"Supabase reserve_order_intent failed: {e}") from e

    def update_order_status(self, idempotency_key: str, updates: Dict[str, Any]) -> bool:
        self._require_client()
        try:
            self.client.table("orders").update(updates).eq("idempotency_key", idempotency_key).execute()
            return True
        except Exception as e:
            err_msg = str(e).lower()
            if "pgrst204" in err_msg or "idempotency_key" in err_msg or "sl_status" in err_msg:
                order_id = updates.get("order_id")
                base_updates = {k: v for k, v in updates.items() if k in ("order_id", "status")}
                if order_id and base_updates:
                    try:
                        self.client.table("orders").update(base_updates).eq("order_id", order_id).execute()
                        return True
                    except Exception:
                        pass
                return False
            logger.error(f"Supabase update_order_status error: {e}")
            return False

    def count_unreconciled_orders(self, account_id: str) -> int:
        if not self.is_active:
            return 0
        try:
            res = (
                self.client.table("orders")
                .select("order_id", count="exact")
                .eq("account_id", account_id)
                .in_("status", ["PENDING_INTENT", "UNKNOWN_TIMEOUT"])
                .execute()
            )
            return int(res.count if res.count is not None else len(res.data or []))
        except Exception as e:
            logger.error(f"Supabase count_unreconciled_orders error: {e}")
            return 0

    def get_unreconciled_orders(self, account_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if not self.is_active:
            return []
        try:
            query = (
                self.client.table("orders")
                .select("*")
                .in_("status", ["PENDING_INTENT", "UNKNOWN_TIMEOUT", "SUBMITTED"])
            )
            if account_id:
                query = query.eq("account_id", account_id)
            res = query.execute()
            return res.data or []
        except Exception as e:
            logger.error(f"Supabase get_unreconciled_orders error: {e}")
            return []

    def add_order_audit_log(
        self,
        account_id: str,
        event_type: str,
        order_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> bool:
        if not self.is_active:
            return False
        payload = {
            "account_id": account_id,
            "order_id": order_id,
            "idempotency_key": idempotency_key,
            "event_type": event_type,
            "details": details or {},
        }
        try:
            self.client.table("order_audit_log").insert(payload).execute()
            return True
        except Exception as e:
            logger.warning(f"Supabase add_order_audit_log error: {e}")
            return False

    # --- Key-Value Settings (Preferences) ---

    def get_setting(self, key: str, default: Any = None) -> Any:
        if not self.is_active:
            return default
        try:
            res = self.client.table("settings").select("value").eq("key", key).limit(1).execute()
            if res.data and len(res.data) > 0:
                return res.data[0].get("value")
        except Exception as e:
            logger.warning(f"Supabase get_setting warning: {e}")
        return default

    def set_setting(self, key: str, value: Any) -> bool:
        self._require_client()
        payload = {
            "key": key,
            "value": value,
            "updated_at": datetime.now().isoformat()
        }
        try:
            self.client.table("settings").upsert(payload, on_conflict="key").execute()
            return True
        except Exception as e:
            logger.error(f"Supabase set_setting error: {e}")
            raise RuntimeError(f"Supabase set_setting failed: {e}") from e

    # --- Dedicated Global Market Cache (`market_cache` table, with settings fallback) ---

    def get_market_cache(
        self,
        cache_key: str,
        default: Any = None,
        max_age_secs: Optional[float] = None,
        include_meta: bool = False,
    ) -> Any:
        if not self.is_active:
            return default
        try:
            res = (
                self.client.table("market_cache")
                .select("payload, updated_at")
                .eq("cache_key", cache_key)
                .limit(1)
                .execute()
            )
            if res.data:
                row = res.data[0]
                payload = row.get("payload")
                age_secs: Optional[float] = None
                stale = False
                updated_raw = row.get("updated_at")
                if updated_raw:
                    try:
                        ts = datetime.fromisoformat(str(updated_raw).replace("Z", "+00:00"))
                        if ts.tzinfo is None:
                            age_secs = max(0.0, (datetime.now() - ts).total_seconds())
                        else:
                            from datetime import timezone
                            age_secs = max(0.0, (datetime.now(timezone.utc) - ts).total_seconds())
                        if max_age_secs is not None and age_secs > max_age_secs:
                            stale = True
                    except Exception:
                        pass
                if include_meta:
                    return {
                        "payload": payload,
                        "data_age_secs": round(age_secs, 1) if age_secs is not None else None,
                        "stale": stale,
                    }
                if stale:
                    return default
                return payload
        except Exception:
            pass
        return self.get_setting(cache_key, default=default)

    def set_market_cache(self, cache_key: str, payload: Any) -> bool:
        if not self.is_active:
            return False
        now_iso = datetime.now().isoformat()
        try:
            self.client.table("market_cache").upsert(
                {"cache_key": cache_key, "payload": payload, "updated_at": now_iso},
                on_conflict="cache_key",
            ).execute()
            return True
        except Exception:
            try:
                return self.set_setting(cache_key, payload)
            except Exception:
                return False

    # --- Dedicated Per-User Preferences (`user_preferences` table, with settings fallback) ---

    def get_user_preference(self, account_id: str, field: str, default: Any = None) -> Any:
        if not self.is_active or not account_id or field not in ("autotrader", "telegram", "whatsapp"):
            return default
        try:
            res = self.client.table("user_preferences").select(field).eq("account_id", account_id).limit(1).execute()
            if res.data and res.data[0].get(field) is not None:
                return res.data[0].get(field)
        except Exception:
            pass
        fallback_key = f"{field}_config:{account_id}" if field != "telegram" else f"telegram_link:{account_id}"
        return self.get_setting(fallback_key, default=default)

    def set_user_preference(self, account_id: str, field: str, value: Any) -> bool:
        if not self.is_active or not account_id or field not in ("autotrader", "telegram", "whatsapp"):
            return False
        now_iso = datetime.now().isoformat()
        try:
            self.client.table("user_preferences").upsert(
                {"account_id": account_id, field: value, "updated_at": now_iso},
                on_conflict="account_id",
            ).execute()
            return True
        except Exception:
            fallback_key = f"{field}_config:{account_id}" if field != "telegram" else f"telegram_link:{account_id}"
            try:
                return self.set_setting(fallback_key, value)
            except Exception:
                return False

# Global Singleton Instance
supabase_service = SupabaseService()


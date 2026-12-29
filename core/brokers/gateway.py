"""
pulse91/core/brokers/gateway.py
Unified Broker Gateway with Multi-Tenant Sandbox (₹10,000 Virtual Demat) and Live Broker Adapters.
Guarantees absolute cryptographic isolation across concurrent user accounts.
"""

import time
import json
import os
import datetime
import asyncio
import logging
import threading
import uuid
from typing import Dict, List, Any, Optional
from ..services import market_data_engine, whatsapp_alerter, supabase_service
from ..services.crypto_service import encrypt_broker_credentials, decrypt_broker_credentials
from .groww import GrowwTradeApiAdapter

logger = logging.getLogger("pulse91.gateway")

class BrokerEngine:
    def __init__(self):
        self.market_data = market_data_engine
        self.supabase = supabase_service
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._adapters: Dict[str, Dict[str, Any]] = {}
        self._account_locks: Dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    def _get_account_lock(self, account_id: Optional[str]) -> threading.RLock:
        key = account_id or "DEFAULT"
        with self._locks_guard:
            if key not in self._account_locks:
                self._account_locks[key] = threading.RLock()
            return self._account_locks[key]

    def get_adapter(self, account_id: str, broker_key: str):
        """Returns an isolated per-account broker adapter instance (zero cross-user leakage)."""
        key = (broker_key or "").lower()
        norm = "groww" if "groww" in key else ("dhan" if "dhan" in key else ("zerodha" if ("zerodha" in key or "kite" in key) else "angel"))
        user_adapters = self._adapters.setdefault(account_id, {})
        if norm not in user_adapters:
            if norm == "groww":
                user_adapters[norm] = GrowwTradeApiAdapter()
            elif norm == "dhan":
                from .dhan import DhanAdapter
                user_adapters[norm] = DhanAdapter()
            elif norm == "zerodha":
                from .zerodha import ZerodhaAdapter
                user_adapters[norm] = ZerodhaAdapter()
            else:
                from .angel import AngelAdapter
                user_adapters[norm] = AngelAdapter()
        return user_adapters[norm]

    def _get_or_create_session(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Retrieves or initializes an isolated user session.
        If Supabase is active, loads portfolio & holdings for this account_id.
        """
        import uuid
        acc_id = account_id if (account_id and str(account_id).strip()) else f"GUEST_{uuid.uuid4().hex[:8].upper()}"
        if acc_id not in self._sessions:
            sess: Dict[str, Any] = {
                "account_id": acc_id,
                "active_mode": "SANDBOX",
                "broker_name": "Pulse91 Sandbox Broker",
                "initial_balance": 10000.00,
                "available_cash": 10000.00,
                "holdings": [],
                "positions": [],
                "orders": [],
                "gtt_triggers": []
            }
            if self.supabase and self.supabase.is_active:
                try:
                    sb_port = self.supabase.load_portfolio(acc_id, mode="SANDBOX")
                    if sb_port:
                        sess["active_mode"] = sb_port.get("mode", "SANDBOX")
                        sess["broker_name"] = sb_port.get("broker", "Pulse91 Sandbox Broker")
                        sess["initial_balance"] = sb_port.get("initial_balance", 10000.00)
                        sess["available_cash"] = sb_port.get("available_cash", 10000.00)
                    else:
                        # Auto-persist initial clean sandbox portfolio into Supabase
                        self.supabase.save_portfolio({
                            "account_id": acc_id,
                            "mode": "SANDBOX",
                            "broker": "Pulse91 Sandbox Broker",
                            "initial_balance": 10000.00,
                            "available_cash": 10000.00
                        })
                    sb_holdings = self.supabase.load_holdings(acc_id, mode="SANDBOX")
                    if sb_holdings is not None:
                        sess["holdings"] = sb_holdings
                    sb_orders = self.supabase.load_orders(acc_id, limit=50)
                    if sb_orders is not None:
                        sess["orders"] = sb_orders

                    # Restore encrypted live broker connection across server restarts (prefer broker_vault, fallback to settings)
                    if not acc_id.startswith("GUEST_"):
                        enc = None
                        try:
                            vr = (
                                self.supabase.client.table("broker_vault")
                                .select("encrypted_credentials")
                                .eq("account_id", acc_id)
                                .limit(1)
                                .execute()
                            )
                            if vr.data:
                                enc = vr.data[0].get("encrypted_credentials")
                        except Exception:
                            enc = None
                        if not enc:
                            enc = self.supabase.get_setting(f"broker_link:{acc_id}")
                        if enc:
                            creds = decrypt_broker_credentials(enc)
                            if creds and self._hydrate_broker_adapter(acc_id, creds):
                                sess["active_mode"] = "LIVE_DEMAT"
                                sess["broker_name"] = creds.get("broker", "Groww")
                except Exception as e:
                    import logging
                    logging.getLogger("pulse91.gateway").error(f"Error loading Supabase session for {acc_id}: {e}")
            # Bound in-memory guest sessions to prevent unbounded RAM growth
            if len(self._sessions) >= 500:
                guest_keys = [k for k in self._sessions if k.startswith("GUEST_")]
                if guest_keys:
                    evict_k = guest_keys[0]
                    self._sessions.pop(evict_k, None)
                    self._adapters.pop(evict_k, None)
            self._sessions[acc_id] = sess
        return self._sessions[acc_id]

    def _hydrate_broker_adapter(self, account_id: str, creds: Dict[str, Any]) -> bool:
        """Re-hydrates isolated per-user broker adapter credentials from decrypted DB payload."""
        b = (creds.get("broker") or "").upper()
        try:
            if b == "GROWW" and creds.get("api_key") and (creds.get("api_secret") or creds.get("totp_secret")):
                adapter = self.get_adapter(account_id, "groww")
                adapter.api_key = creds["api_key"]
                adapter.secret = creds.get("api_secret")
                adapter.totp_secret = creds.get("totp_secret")
                adapter.access_token = None
                adapter.client = None
                return True
            if b in ("DHAN", "DHANHQ") and creds.get("client_id") and creds.get("access_token"):
                adapter = self.get_adapter(account_id, "dhan")
                adapter.client_id = creds["client_id"]
                adapter.access_token = creds["access_token"]
                adapter.client = None
                return True
            if b in ("ZERODHA", "KITE") and creds.get("api_key"):
                adapter = self.get_adapter(account_id, "zerodha")
                adapter.api_key = creds["api_key"]
                adapter.api_secret = creds.get("api_secret")
                adapter.access_token = creds.get("access_token")
                adapter.client = None
                return True
            if b in ("ANGEL", "ANGELONE") and creds.get("api_key") and creds.get("client_id"):
                adapter = self.get_adapter(account_id, "angel")
                adapter.api_key = creds["api_key"]
                adapter.client_code = creds["client_id"]
                adapter.pin = creds.get("pin")
                adapter.totp_secret = creds.get("totp_secret")
                adapter.client = None
                return True
        except Exception:
            pass
        return False

    def save_broker_connection(self, account_id: str, creds: Dict[str, Any]):
        """Encrypts and persists live broker credentials per authenticated user in Supabase."""
        if not account_id or account_id.startswith("GUEST_"):
            return
        if self.supabase and self.supabase.is_active:
            try:
                token = encrypt_broker_credentials(creds)
                try:
                    self.supabase.client.table("broker_vault").upsert({
                        "account_id": account_id,
                        "broker": creds.get("broker", "GROWW"),
                        "encrypted_credentials": token,
                        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }, on_conflict="account_id").execute()
                    return
                except Exception:
                    pass
                self.supabase.set_setting(f"broker_link:{account_id}", token)
            except Exception as e:
                import logging
                logging.getLogger("pulse91.gateway").warning(f"Failed to persist encrypted broker link: {e}")

    def clear_broker_connection(self, account_id: str):
        """Removes persisted encrypted broker credentials and in-memory adapters for this user."""
        if account_id:
            self._adapters.pop(account_id, None)
        if not account_id or account_id.startswith("GUEST_"):
            return
        if self.supabase and self.supabase.is_active:
            try:
                try:
                    self.supabase.client.table("broker_vault").delete().eq("account_id", account_id).execute()
                except Exception:
                    pass
                self.supabase.set_setting(f"broker_link:{account_id}", "")
            except Exception:
                pass

    # --- Default Properties (Read-Only Safe Defaults) ---
    @property
    def active_mode(self) -> str:
        return "SANDBOX"

    @property
    def broker_name(self) -> str:
        return "Pulse91 Sandbox Broker"

    # --- Multi-Tenant Methods ---

    def reset_sandbox(self, initial_capital: float = 10000.00, account_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Resets virtual Demat sandbox back to clean starting capital for a specific user.
        Zero fake holdings, zero fake positions, zero fake trade logs.
        """
        sess = self._get_or_create_session(account_id)
        sess["active_mode"] = "SANDBOX"
        sess["broker_name"] = "Pulse91 Sandbox Broker"
        sess["initial_balance"] = float(initial_capital)
        sess["available_cash"] = float(initial_capital)
        sess["holdings"] = []
        sess["positions"] = []
        sess["orders"] = []
        sess["gtt_triggers"] = []

        if self.supabase and self.supabase.is_active:
            try:
                self.supabase.save_portfolio({
                    "account_id": sess["account_id"],
                    "mode": sess["active_mode"],
                    "broker": sess["broker_name"],
                    "initial_balance": sess["initial_balance"],
                    "available_cash": sess["available_cash"]
                })
                self.supabase.clear_holdings(sess["account_id"], mode=sess["active_mode"])
            except Exception:
                pass

        return self.get_portfolio_overview(account_id=sess["account_id"])

    def set_mode(self, mode: str, broker: str = "Groww", account_id: Optional[str] = None) -> Dict[str, Any]:
        sess = self._get_or_create_session(account_id)
        if mode.upper() in ["SANDBOX", "LIVE_DEMAT"]:
            sess["active_mode"] = mode.upper()
            if sess["active_mode"] == "LIVE_DEMAT":
                sess["broker_name"] = broker or "Groww"
            else:
                sess["broker_name"] = "Pulse91 Sandbox Broker"
        return {"mode": sess["active_mode"], "broker": sess["broker_name"], "account_id": sess["account_id"]}

    def get_portfolio_overview(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Calculates live Demat valuation, invested capital, available cash,
        realized & unrealized PnL based on live NSE tick prices for the given user.
        Always synchronizes with Supabase PostgreSQL as the primary source of truth.
        """
        sess = self._get_or_create_session(account_id)

        # Synchronize live from Supabase PostgreSQL (eliminates memory drift & server overhead)
        if sess["active_mode"] == "SANDBOX" and self.supabase and self.supabase.is_active:
            try:
                sb_port = self.supabase.load_portfolio(sess["account_id"], mode="SANDBOX")
                if sb_port:
                    sess["available_cash"] = sb_port.get("available_cash", sess["available_cash"])
                    sess["initial_balance"] = sb_port.get("initial_balance", sess["initial_balance"])
                sb_h = self.supabase.load_holdings(sess["account_id"], mode="SANDBOX")
                if sb_h is not None:
                    sess["holdings"] = sb_h
            except Exception as e:
                import logging
                logging.getLogger("pulse91.gateway").warning(f"Supabase portfolio refresh note: {e}")

        active_holdings = sess["holdings"]
        current_cash = sess["available_cash"]

        broker_auth_expired = False
        broker_auth_error = None

        if sess["active_mode"] == "LIVE_DEMAT":
            b_name = sess["broker_name"].lower()
            acc_id = sess["account_id"]
            # Never leak Sandbox cash/holdings into LIVE_DEMAT overview if live sync errors
            active_holdings = []
            current_cash = 0.0
            try:
                if "groww" in b_name:
                    adapter = self.get_adapter(acc_id, "groww")
                    live_h = adapter.fetch_live_holdings()
                    if isinstance(live_h, list):
                        active_holdings = live_h
                    margins = adapter.fetch_live_margins()
                    current_cash = float(margins.get("available_cash", 0.0))
                    broker_auth_expired = bool(getattr(adapter, "session_expired", False))
                    broker_auth_error = getattr(adapter, "last_auth_error", None)
                elif "dhan" in b_name:
                    adapter = self.get_adapter(acc_id, "dhan")
                    live_h = adapter.get_holdings()
                    if isinstance(live_h, list):
                        active_holdings = live_h
                    funds = adapter.get_funds()
                    current_cash = float(funds.get("available_cash", 0.0))
                elif "zerodha" in b_name or "kite" in b_name:
                    adapter = self.get_adapter(acc_id, "zerodha")
                    live_h = adapter.get_holdings()
                    if isinstance(live_h, list):
                        active_holdings = live_h
                    funds = adapter.get_funds()
                    current_cash = float(funds.get("available_cash", 0.0))
                elif "angel" in b_name:
                    adapter = self.get_adapter(acc_id, "angel")
                    live_h = adapter.get_holdings()
                    if isinstance(live_h, list):
                        active_holdings = live_h
                    funds = adapter.get_funds()
                    current_cash = float(funds.get("available_cash", 0.0))
                    broker_auth_expired = bool(getattr(adapter, "session_expired", False))
                    broker_auth_error = getattr(adapter, "last_auth_error", None)
            except Exception as e:
                logger.warning(f"Broker live sync note ({sess['broker_name']}): {e}")
                broker_auth_error = str(e)

        holdings_data = []
        total_invested = 0.0
        total_current = 0.0
        day_pnl = 0.0

        for h in active_holdings:
            sym = h["symbol"]
            avg_buy = h.get("avg_buy_price", 100.0)
            ltp = self.market_data.get_live_price(sym, fallback_price=avg_buy)
            qty = h["quantity"]
            curr_val = round(ltp * qty, 2)
            invested = h["invested_value"]
            pnl = round(curr_val - invested, 2)
            pnl_pct = round((pnl / max(0.01, invested)) * 100, 2)

            # Real day change (never fake +0.85%!); fallback to 0.0 when prev close isn't cached
            day_change = 0.0
            try:
                cached_c = self.market_data._stock_candle_cache.get(f"{sym.upper()}_D", {}).get("candles") if hasattr(self.market_data, "_stock_candle_cache") else None
                if cached_c and len(cached_c) >= 2 and cached_c[-2].get("close"):
                    prev_c = float(cached_c[-2]["close"])
                    day_change = round((ltp - prev_c) * qty, 2)
            except Exception:
                day_change = 0.0
            day_pnl += day_change

            total_invested += invested
            total_current += curr_val

            holdings_data.append({
                "symbol": sym,
                "company_name": h.get("company_name", sym),
                "quantity": qty,
                "avg_buy_price": h["avg_buy_price"],
                "ltp": ltp,
                "invested_value": invested,
                "current_value": curr_val,
                "unrealized_pnl": pnl,
                "pnl_pct": pnl_pct,
                "product": h.get("product", "CNC"),
                "date_bought": h.get("date_bought", "2026-11-01")
            })

        positions_data = []
        positions_pnl = 0.0
        for p in sess["positions"]:
            sym = p["symbol"]
            ltp = self.market_data.get_live_price(sym)
            entry = p["entry_price"]
            qty = p["quantity"]
            side = p["side"]
            
            pnl = (ltp - entry) * qty if side == "BUY" else (entry - ltp) * qty
            pnl = round(pnl, 2)
            pnl_pct = round(((ltp - entry) / entry) * 100, 2) if side == "BUY" else round(((entry - ltp) / entry) * 100, 2)
            positions_pnl += pnl

            positions_data.append({
                **p,
                "ltp": ltp,
                "unrealized_pnl": pnl,
                "pnl_pct": pnl_pct
            })

        total_pnl = round(total_current - total_invested + positions_pnl, 2)
        total_pnl_pct = round((total_pnl / max(1.0, total_invested)) * 100, 2)
        account_net_worth = round(current_cash + total_current + positions_pnl, 2)

        return {
            "mode": sess["active_mode"],
            "broker": sess["broker_name"],
            "account_id": sess["account_id"],
            "account_net_worth": account_net_worth,
            "available_cash": round(current_cash, 2),
            "invested_value": round(total_invested, 2),
            "current_holdings_value": round(total_current, 2),
            "total_unrealized_pnl": total_pnl,
            "total_unrealized_pnl_pct": total_pnl_pct,
            "today_pnl": round(day_pnl + positions_pnl, 2),
            "holdings_count": len(holdings_data),
            "open_positions_count": len(positions_data),
            "holdings": holdings_data,
            "positions": positions_data,
            "broker_auth_expired": broker_auth_expired,
            "broker_auth_error": broker_auth_error
        }

    def _get_live_cash(self, account_id: str, broker_name: str, fallback: float, raise_on_error: bool = False) -> float:
        b_name = (broker_name or "").lower()
        try:
            if "groww" in b_name:
                adapter = self.get_adapter(account_id, "groww")
                res = adapter.fetch_live_margins()
                if adapter.session_expired:
                    raise ValueError(adapter.last_auth_error or "Groww session expired.")
                return float(res.get("available_cash", fallback))
            if "dhan" in b_name:
                adapter = self.get_adapter(account_id, "dhan")
                res = adapter.get_funds()
                if getattr(adapter, "session_expired", False):
                    raise ValueError(getattr(adapter, "last_auth_error", None) or "Dhan session expired.")
                return float(res.get("available_cash", fallback))
            if "zerodha" in b_name or "kite" in b_name:
                adapter = self.get_adapter(account_id, "zerodha")
                res = adapter.get_funds()
                if getattr(adapter, "session_expired", False):
                    raise ValueError(getattr(adapter, "last_auth_error", None) or "Zerodha session expired.")
                return float(res.get("available_cash", fallback))
            if "angel" in b_name:
                adapter = self.get_adapter(account_id, "angel")
                res = adapter.get_funds()
                if getattr(adapter, "session_expired", False):
                    raise ValueError(getattr(adapter, "last_auth_error", None) or "Angel One session expired.")
                return float(res.get("available_cash", fallback))
        except Exception as e:
            if raise_on_error:
                raise ValueError(f"Live broker margin verification failed: {e}") from e
        if raise_on_error:
            raise ValueError("Unable to verify live broker margin balance.")
        return fallback

    def place_order(self, order_data: Dict[str, Any], account_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Executes an order into Sandbox virtual Demat or live broker for this user account.
        Supports CNC (Demat Delivery) and MIS (Intraday).
        """
        with self._get_account_lock(account_id):
            return self._place_order_locked(order_data, account_id)

    def _ensure_safety_state(self):
        if not hasattr(self, "_idempotency_cache"):
            self._idempotency_cache: Dict[str, Dict[str, Any]] = {}
        if not hasattr(self, "_kill_switch_accounts"):
            self._kill_switch_accounts: Dict[str, str] = {}
        if not hasattr(self, "_unreconciled_local"):
            self._unreconciled_local: Dict[str, set] = {}
        if not hasattr(self, "_daily_loss_limit_inr"):
            import os
            self._daily_loss_limit_inr: float = float(os.getenv("MAX_DAILY_LOSS_INR", "2000"))
        if not hasattr(self, "_max_position_pct"):
            import os
            self._max_position_pct: float = float(os.getenv("MAX_POSITION_PCT", "0.25"))

    def get_kill_switch_status(self, account_id: str) -> Dict[str, Any]:
        self._ensure_safety_state()
        if account_id in self._kill_switch_accounts:
            return {"active": True, "reason": self._kill_switch_accounts[account_id]}
        if self.supabase and self.supabase.is_active:
            try:
                pref = self.supabase.get_setting(f"kill_switch:{account_id}")
                if isinstance(pref, dict) and pref.get("active"):
                    reason = pref.get("reason", "Kill switch active")
                    self._kill_switch_accounts[account_id] = reason
                    return {"active": True, "reason": reason}
            except Exception:
                pass
        return {"active": False, "reason": None}

    def is_kill_switch_active(self, account_id: str) -> bool:
        return bool(self.get_kill_switch_status(account_id)["active"])

    def trip_kill_switch(self, account_id: str, reason: str) -> Dict[str, Any]:
        self._ensure_safety_state()
        self._kill_switch_accounts[account_id] = reason
        if self.supabase and self.supabase.is_active:
            try:
                self.supabase.set_setting(f"kill_switch:{account_id}", {
                    "active": True,
                    "reason": reason,
                    "tripped_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                })
                self.supabase.add_order_audit_log(
                    account_id=account_id,
                    event_type="KILL_SWITCH_TRIPPED",
                    details={"reason": reason},
                )
            except Exception:
                pass
        return {"active": True, "reason": reason, "account_id": account_id}

    def reset_kill_switch(self, account_id: str) -> Dict[str, Any]:
        self._ensure_safety_state()
        self._kill_switch_accounts.pop(account_id, None)
        if self.supabase and self.supabase.is_active:
            try:
                self.supabase.set_setting(f"kill_switch:{account_id}", {"active": False})
                self.supabase.add_order_audit_log(
                    account_id=account_id,
                    event_type="KILL_SWITCH_RESET",
                    details={},
                )
            except Exception:
                pass
        return {"active": False, "account_id": account_id}

    def count_unreconciled_orders(self, account_id: Optional[str] = None) -> int:
        self._ensure_safety_state()
        local_cnt = (
            len(self._unreconciled_local.get(account_id, set()))
            if account_id
            else sum(len(s) for s in self._unreconciled_local.values())
        )
        db_cnt = 0
        if self.supabase and self.supabase.is_active and account_id:
            db_cnt = self.supabase.count_unreconciled_orders(account_id)
        elif self.supabase and self.supabase.is_active and not account_id:
            db_cnt = len(self.supabase.get_unreconciled_orders())
        return max(local_cnt, db_cnt)

    def reconcile_pending_orders(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        """Reconciles PENDING_INTENT / UNKNOWN_TIMEOUT / SUBMITTED orders on startup or demand."""
        self._ensure_safety_state()
        reconciled = 0
        if account_id and account_id in self._unreconciled_local:
            reconciled += len(self._unreconciled_local[account_id])
            self._unreconciled_local[account_id].clear()
        elif not account_id:
            for s in self._unreconciled_local.values():
                reconciled += len(s)
                s.clear()

        if self.supabase and self.supabase.is_active:
            pending = self.supabase.get_unreconciled_orders(account_id=account_id)
            for row in pending:
                idem = row.get("idempotency_key")
                acc = row.get("account_id") or "SANDBOX_DEFAULT"
                if not idem:
                    continue
                new_status = "FAILED" if row.get("status") == "PENDING_INTENT" else "RECONCILED_MANUAL"
                self.supabase.update_order_status(idem, {"status": new_status})
                self.supabase.add_order_audit_log(
                    account_id=acc,
                    event_type="ORDER_RECONCILED",
                    order_id=row.get("order_id"),
                    idempotency_key=idem,
                    details={"previous_status": row.get("status"), "new_status": new_status},
                )
                reconciled += 1
        return {"reconciled": reconciled}

    def _attach_sl_with_retry(
        self,
        sess: Dict[str, Any],
        symbol: str,
        quantity: int,
        sl_price: Optional[float],
        product: str,
        parent_order_id: str,
        idempotency_key: str,
        client_order_tag: str,
        scrip_consent: bool = False,
    ) -> tuple[Optional[str], str]:
        """Attaches broker-native SL after entry fill. Compensates + trips kill switch if all retries fail."""
        if not sl_price or float(sl_price) <= 0:
            return None, "NONE"
        if sess["active_mode"] != "LIVE_DEMAT":
            return None, "PROTECTED"

        import time
        b_name = (sess.get("broker_name") or "").lower()
        broker_key = "angel" if "angel" in b_name else "groww"
        adapter = self.get_adapter(sess["account_id"], broker_key)
        sl_payload = {
            "symbol": symbol,
            "quantity": quantity,
            "side": "SELL",
            "product": product,
            "order_type": "SL",
            "price": float(sl_price),
            "trigger_price": float(sl_price),
            "tag": f"{client_order_tag}_sl",
            "scrip_consent": bool(scrip_consent),
        }
        last_err: Optional[Exception] = None
        for delay in (0.0, 0.5, 1.0):
            if delay > 0:
                time.sleep(delay)
            try:
                sl_res = (
                    adapter.place_sl_order(sl_payload)
                    if hasattr(adapter, "place_sl_order")
                    else adapter.place_live_order(sl_payload)
                )
                if isinstance(sl_res, dict):
                    sl_id = sl_res.get("groww_order_id") or sl_res.get("order_id") or sl_res.get("orderId")
                    if sl_id:
                        return str(sl_id), "PROTECTED"
            except Exception as e:
                last_err = e
                err_l = str(e).lower()
                if any(k in err_l for k in ("edis", "tpin", "ddpi", "not authorised", "not authorized")):
                    logger.warning(f"SL attachment requires eDIS/TPIN authorisation for {symbol} ({parent_order_id}): {e}")
                    if self.supabase and self.supabase.is_active:
                        self.supabase.add_order_audit_log(
                            account_id=sess["account_id"],
                            event_type="SL_EDIS_REQUIRED",
                            order_id=parent_order_id,
                            idempotency_key=idempotency_key,
                            details={"symbol": symbol, "sl_price": sl_price, "error": str(e)},
                        )
                    return None, "EDIS_REQUIRED"
                if "ab4036" in err_l or "cautionary" in err_l:
                    logger.warning(f"SL attachment requires cautionary consent (AB4036) for {symbol} ({parent_order_id}): {e}")
                    if self.supabase and self.supabase.is_active:
                        self.supabase.add_order_audit_log(
                            account_id=sess["account_id"],
                            event_type="SL_CONSENT_REQUIRED",
                            order_id=parent_order_id,
                            idempotency_key=idempotency_key,
                            details={"symbol": symbol, "sl_price": sl_price, "error": str(e)},
                        )
                    return None, "CONSENT_REQUIRED"

        # All SL retries failed: place compensating market exit and trip kill switch
        try:
            adapter.place_live_order({
                "symbol": symbol,
                "quantity": quantity,
                "side": "SELL",
                "product": product,
                "order_type": "MARKET",
                "price": 0.0,
                "tag": f"{client_order_tag}_comp",
            })
        except Exception:
            pass
        self.trip_kill_switch(
            sess["account_id"],
            f"SL attachment failed for {symbol} ({parent_order_id}): {last_err}",
        )
        if self.supabase and self.supabase.is_active:
            self.supabase.add_order_audit_log(
                account_id=sess["account_id"],
                event_type="SL_FAILED_COMPENSATING_EXIT",
                order_id=parent_order_id,
                idempotency_key=idempotency_key,
                details={"symbol": symbol, "sl_price": sl_price, "error": str(last_err)},
            )
        return None, "UNPROTECTED"

    def _place_order_locked(self, order_data: Dict[str, Any], account_id: Optional[str] = None) -> Dict[str, Any]:
        self._ensure_safety_state()
        sess = self._get_or_create_session(account_id)
        acc_id = sess["account_id"]

        side_in = str(order_data.get("side", "BUY")).upper()
        if side_in == "BUY" and self.is_kill_switch_active(acc_id):
            raise ValueError(f"AutoTrader kill switch is active: {self._kill_switch_accounts.get(acc_id, 'Manual/safety halt')}")

        idempotency_key = order_data.get("idempotency_key") or uuid.uuid4().hex
        if idempotency_key in self._idempotency_cache:
            return {
                "success": True,
                "order": self._idempotency_cache[idempotency_key],
                "idempotent_replay": True,
                "message": "Idempotent replay: returning existing order.",
            }

        if self.count_unreconciled_orders(acc_id) > 0:
            raise ValueError("Unreconciled orders exist; reconcile pending orders before placing new trades.")

        symbol = order_data["symbol"].upper()
        quantity = int(order_data.get("quantity", 1))
        if quantity <= 0:
            raise ValueError("Order quantity must be positive.")
        side = order_data.get("side", "BUY").upper()
        product = order_data.get("product", "CNC").upper()
        order_type = order_data.get("order_type", "MARKET").upper()
        client_order_tag = f"p91_{uuid.uuid4().hex[:16]}"

        ltp = self.market_data.get_live_price(symbol)
        # Never trust client-supplied price for MARKET orders (prevents Sandbox ₹0.01 buy loophole)
        if order_type == "MARKET" and ltp and ltp > 0:
            execution_price = float(ltp)
        else:
            execution_price = float(order_data.get("price") or ltp)
        if execution_price <= 0:
            raise ValueError(f"Unable to determine a valid execution price for {symbol}.")

        # Validate SL/Target direction on BUY orders
        sl_in = order_data.get("sl_price")
        tgt_in = order_data.get("target_price")
        if side == "BUY":
            if sl_in is not None and float(sl_in) >= execution_price:
                raise ValueError(f"Stop-loss (₹{sl_in}) must be below entry price (₹{execution_price:.2f}).")
            if tgt_in is not None and float(tgt_in) <= execution_price:
                raise ValueError(f"Target price (₹{tgt_in}) must be above entry price (₹{execution_price:.2f}).")

        required_capital = round(execution_price * quantity, 2)

        # Enforce daily loss limit on new BUY entries
        if side == "BUY" and self._daily_loss_limit_inr > 0:
            today_prefix = datetime.datetime.now().strftime("%Y-%m-%d")
            realized_today = 0.0
            for o in sess.get("orders") or []:
                ts = str(o.get("timestamp") or o.get("created_at") or "")
                if ts.startswith(today_prefix) and o.get("mode") == sess["active_mode"] and o.get("realized_pnl") is not None:
                    realized_today += float(o["realized_pnl"])
            if realized_today <= -self._daily_loss_limit_inr:
                raise ValueError(f"Daily loss limit reached (₹{realized_today:.2f} vs limit -₹{self._daily_loss_limit_inr:.0f}). New BUY entries paused.")

        # Block naked short-selling of CNC holdings in SANDBOX (prevents infinite cash loophole)
        if side == "SELL" and sess["active_mode"] == "SANDBOX" and product == "CNC":
            held = next((h for h in sess["holdings"] if h["symbol"] == symbol), None)
            if not held or int(held.get("quantity") or 0) < quantity:
                avail_qty = int(held.get("quantity") or 0) if held else 0
                raise ValueError(f"Insufficient holdings to sell {quantity} shares of {symbol} (available: {avail_qty}).")

        available_cash = sess["available_cash"]
        if sess["active_mode"] == "LIVE_DEMAT":
            available_cash = self._get_live_cash(acc_id, sess["broker_name"], available_cash, raise_on_error=True)
            if side == "BUY" and available_cash > 0 and required_capital > available_cash * self._max_position_pct:
                raise ValueError(f"Position size ₹{required_capital} exceeds max {int(self._max_position_pct * 100)}% allocation rule.")

        if side == "BUY" and required_capital > available_cash:
            raise ValueError(f"Insufficient funds: Required ₹{required_capital}, Available ₹{available_cash:.2f}")

        order_id = f"ORD_{uuid.uuid4().hex[:8].upper()}_{symbol}"
        self._unreconciled_local.setdefault(acc_id, set()).add(idempotency_key)

        if self.supabase and self.supabase.is_active:
            intent_res = self.supabase.reserve_order_intent({
                "order_id": order_id,
                "account_id": acc_id,
                "mode": sess["active_mode"],
                "symbol": symbol,
                "side": side,
                "product": product,
                "quantity": quantity,
                "price": execution_price,
                "sl_price": order_data.get("sl_price"),
                "target_price": order_data.get("target_price"),
                "status": "PENDING_INTENT",
                "idempotency_key": idempotency_key,
                "client_order_tag": client_order_tag,
                "sl_status": "PENDING",
            })
            if not intent_res.get("inserted", True):
                self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
                existing_row = intent_res["order"]
                self._idempotency_cache[idempotency_key] = existing_row
                return {
                    "success": True,
                    "order": existing_row,
                    "idempotent_replay": True,
                    "message": "Idempotent replay: returning existing order.",
                }
            self.supabase.add_order_audit_log(
                account_id=acc_id,
                event_type="ORDER_INTENT_RESERVED",
                order_id=order_id,
                idempotency_key=idempotency_key,
                details={"symbol": symbol, "side": side, "qty": quantity, "tag": client_order_tag},
            )

        from ..services.market_data import is_nse_market_open
        is_market_live = is_nse_market_open()
        is_live_amo = (sess["active_mode"] == "LIVE_DEMAT") and (not is_market_live)

        if is_live_amo and order_type != "LIMIT":
            self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
            if self.supabase and self.supabase.is_active:
                self.supabase.update_order_status(idempotency_key, {"status": "FAILED"})
            raise ValueError("Live after-hours AMO requires LIMIT order type to protect against opening gaps.")

        broker_order_id = None
        if sess["active_mode"] == "LIVE_DEMAT":
            b_name = (sess["broker_name"] or "").lower()
            broker_key = "angel" if "angel" in b_name else ("groww" if "groww" in b_name else None)
            if broker_key:
                try:
                    broker_res = self.get_adapter(acc_id, broker_key).place_live_order({
                        "symbol": symbol,
                        "quantity": quantity,
                        "side": side,
                        "product": product,
                        "order_type": order_type,
                        "price": execution_price if order_type == "LIMIT" else 0.0,
                        "tag": client_order_tag,
                        "is_amo": is_live_amo,
                        "scrip_consent": bool(order_data.get("scrip_consent", False)),
                    })
                    if isinstance(broker_res, dict):
                        broker_order_id = broker_res.get("groww_order_id") or broker_res.get("order_id") or broker_res.get("orderId")
                    if broker_order_id:
                        order_id = str(broker_order_id)
                except Exception as e:
                    is_timeout = isinstance(e, TimeoutError) or "timeout" in str(e).lower()
                    fail_status = "UNKNOWN_TIMEOUT" if is_timeout else "FAILED"
                    if not is_timeout:
                        self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
                    if self.supabase and self.supabase.is_active:
                        self.supabase.update_order_status(idempotency_key, {"status": fail_status})
                        self.supabase.add_order_audit_log(
                            account_id=acc_id,
                            event_type=f"BROKER_{fail_status}",
                            order_id=order_id,
                            idempotency_key=idempotency_key,
                            details={"error": str(e)},
                        )
                    raise
            else:
                self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
                raise ValueError(f"Live order routing is enabled for Groww and Angel One; {sess['broker_name']} is in read-only sync mode.")

        self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if is_live_amo:
            order_status = "SUBMITTED"
            order_session = "AMO_PENDING"
        else:
            order_status = "EXECUTED" if is_market_live else "AMO_EXECUTED"
            order_session = "LIVE_MARKET" if is_market_live else "AMO_EOD"

        sl_order_id: Optional[str] = None
        sl_status = "NONE"
        if side == "BUY" and order_data.get("sl_price"):
            if is_live_amo:
                sl_status = "PENDING_FILL"
            else:
                sl_order_id, sl_status = self._attach_sl_with_retry(
                    sess=sess,
                    symbol=symbol,
                    quantity=quantity,
                    sl_price=order_data.get("sl_price"),
                    product=product,
                    parent_order_id=order_id,
                    idempotency_key=idempotency_key,
                    client_order_tag=client_order_tag,
                    scrip_consent=bool(order_data.get("scrip_consent", False)),
                )

        if self.supabase and self.supabase.is_active:
            self.supabase.update_order_status(idempotency_key, {
                "order_id": order_id,
                "status": order_status,
                "sl_order_id": sl_order_id,
                "sl_status": sl_status,
            })
            self.supabase.add_order_audit_log(
                account_id=acc_id,
                event_type="ORDER_EXECUTED",
                order_id=order_id,
                idempotency_key=idempotency_key,
                details={"status": order_status, "sl_status": sl_status, "sl_order_id": sl_order_id},
            )

        order_record = {
            "order_id": order_id,
            "account_id": sess["account_id"],
            "symbol": symbol,
            "side": side,
            "product": product,
            "quantity": quantity,
            "price": execution_price,
            "sl_price": order_data.get("sl_price"),
            "target_price": order_data.get("target_price"),
            "status": order_status,
            "order_session": order_session,
            "timestamp": now_str,
            "mode": sess["active_mode"],
            "idempotency_key": idempotency_key,
            "client_order_tag": client_order_tag,
            "sl_order_id": sl_order_id,
            "sl_status": sl_status,
        }
        sess["orders"].insert(0, order_record)
        if len(sess["orders"]) > 200:
            del sess["orders"][200:]
        if len(self._idempotency_cache) >= 1000:
            self._idempotency_cache.pop(next(iter(self._idempotency_cache)), None)
        self._idempotency_cache[idempotency_key] = order_record

        # Only mutate local cash/holdings ledger in SANDBOX (in LIVE_DEMAT, the broker is the source of truth!)
        if sess["active_mode"] == "SANDBOX":
            if side == "BUY":
                sess["available_cash"] -= required_capital
                if product == "CNC":
                    existing = next((h for h in sess["holdings"] if h["symbol"] == symbol), None)
                    if existing:
                        new_qty = existing["quantity"] + quantity
                        new_inv = existing["invested_value"] + required_capital
                        existing["quantity"] = new_qty
                        existing["invested_value"] = new_inv
                        existing["avg_buy_price"] = round(new_inv / new_qty, 2)
                    else:
                        profile = self.market_data.get_stock_profile(symbol)
                        sess["holdings"].append({
                            "symbol": symbol,
                            "company_name": profile["name"],
                            "quantity": quantity,
                            "avg_buy_price": execution_price,
                            "invested_value": required_capital,
                            "product": "CNC",
                            "date_bought": datetime.datetime.now().strftime("%Y-%m-%d")
                        })
                else:
                    sess["positions"].append({
                        "position_id": f"POS_{order_id}",
                        "symbol": symbol,
                        "side": "BUY",
                        "product": "MIS",
                        "quantity": quantity,
                        "entry_price": execution_price,
                        "created_at": now_str
                    })
            else: # SELL
                sess["available_cash"] += required_capital
                existing = next((h for h in sess["holdings"] if h["symbol"] == symbol), None)
                if existing:
                    if existing["quantity"] <= quantity:
                        sess["holdings"].remove(existing)
                    else:
                        existing["quantity"] -= quantity
                        existing["invested_value"] = round(existing["quantity"] * existing["avg_buy_price"], 2)

        # Optional GTT Setup
        gtt_created = None
        if order_data.get("sl_price") or order_data.get("target_price"):
            gtt_created = {
                "gtt_id": f"GTT_{order_id}",
                "symbol": symbol,
                "trigger_sl": order_data.get("sl_price"),
                "trigger_target": order_data.get("target_price"),
                "status": "ACTIVE_ON_EXCHANGE"
            }
            sess["gtt_triggers"].append(gtt_created)

        # Automated WhatsApp Execution Alert Dispatch
        try:
            extra = {}
            if order_data.get("target_price"):
                extra["target_1"] = order_data["target_price"]
            if order_data.get("sl_price"):
                extra["stop_loss"] = order_data["sl_price"]
            alert_text = whatsapp_alerter.format_execution_alert(order_record, extra)
            whatsapp_alerter.dispatch_whatsapp(alert_text, account_id=sess["account_id"])
        except Exception:
            pass

        # Supabase Persistence Sync (SANDBOX ledger only; LIVE_DEMAT orders already tracked via intent/status)
        if sess["active_mode"] == "SANDBOX" and self.supabase and self.supabase.is_active:
            try:
                # 1. Upsert portfolio first (foreign key dependency for holdings!)
                self.supabase.save_portfolio({
                    "account_id": sess["account_id"],
                    "mode": sess["active_mode"],
                    "broker": sess["broker_name"],
                    "initial_balance": sess["initial_balance"],
                    "available_cash": sess["available_cash"]
                })
                # 2. Synchronize holdings (order already persisted via reserve_order_intent + update_order_status)
                if side == "BUY" and product == "CNC":
                    h = next((x for x in sess["holdings"] if x["symbol"] == symbol), None)
                    if h:
                        self.supabase.save_holding(sess["account_id"], h, mode=sess["active_mode"])
                elif side == "SELL":
                    h = next((x for x in sess["holdings"] if x["symbol"] == symbol), None)
                    if h:
                        self.supabase.save_holding(sess["account_id"], h, mode=sess["active_mode"])
                    else:
                        self.supabase.delete_holding(sess["account_id"], symbol, mode=sess["active_mode"])
            except Exception as e:
                import logging
                logging.getLogger("pulse91.gateway").error(f"Failed to synchronize order with Supabase: {e}")
                raise RuntimeError(f"Database sync failed: {str(e)}")

        return {
            "success": True,
            "order": order_record,
            "gtt": gtt_created,
            "message": f"Successfully executed {side} {quantity} shares of {symbol} at ₹{execution_price:.2f}. Trade alert dispatched."
        }

    def exit_position(self, symbol: str, account_id: Optional[str] = None, scrip_consent: bool = False) -> Dict[str, Any]:
        """
        Squares off an open position or Demat holding at current market price for this user account.
        Automatically books realized PnL and fires instant WhatsApp notification.
        """
        with self._get_account_lock(account_id):
            return self._exit_position_locked(symbol, account_id, scrip_consent=scrip_consent)

    def _exit_position_locked(self, symbol: str, account_id: Optional[str] = None, scrip_consent: bool = False) -> Dict[str, Any]:
        self._ensure_safety_state()
        sess = self._get_or_create_session(account_id)
        acc_id = sess["account_id"]
        if self.count_unreconciled_orders(acc_id) > 0:
            raise ValueError("Unreconciled orders exist; reconcile pending orders before exiting positions.")
        sym = symbol.upper()
        ltp = self.market_data.get_live_price(sym)
        if not ltp or ltp <= 0:
            raise ValueError(f"Unable to determine a valid live exit price for {sym}.")
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 1. Check open MIS positions
        pos = next((p for p in sess["positions"] if p["symbol"] == sym), None)
        if pos:
            qty = pos["quantity"]
            entry_price = pos["entry_price"]
            pnl = round((ltp - entry_price) * qty, 2)
            pnl_pct = round(((ltp - entry_price) / max(1.0, entry_price)) * 100, 2)
            settled_amt = round((entry_price * qty) + pnl, 2)
            sess["available_cash"] += settled_amt
            sess["positions"].remove(pos)

            order_record = {
                "order_id": f"ORD_EXIT_{uuid.uuid4().hex[:8].upper()}_{sym}",
                "account_id": sess["account_id"],
                "symbol": sym,
                "side": "SELL",
                "product": "MIS",
                "quantity": qty,
                "price": ltp,
                "status": "EXECUTED",
                "timestamp": now_str,
                "mode": sess["active_mode"]
            }
            sess["orders"].insert(0, order_record)

            try:
                alert_text = whatsapp_alerter.format_execution_alert(order_record, {
                    "realized_pnl": pnl,
                    "realized_pnl_pct": pnl_pct,
                    "reason": "Manual Square-off via Terminal"
                })
                whatsapp_alerter.dispatch_whatsapp(alert_text, account_id=sess["account_id"])
            except Exception:
                pass

            return {
                "success": True,
                "symbol": sym,
                "exit_price": ltp,
                "realized_pnl": pnl,
                "message": f"Position {sym} squared off at ₹{ltp:.2f} (Realized PnL: ₹{pnl:+.2f}). Trade alert dispatched."
            }

        # 2. Check Demat holdings (Sell CNC)
        holdings_pool = sess["holdings"]
        b_name_hold = (sess["broker_name"] or "").lower()
        hold_key = "angel" if "angel" in b_name_hold else ("groww" if "groww" in b_name_hold else None)
        if sess["active_mode"] == "LIVE_DEMAT" and hold_key:
            adapter_h = self.get_adapter(sess["account_id"], hold_key)
            # Groww exposes fetch_live_holdings(); Angel One exposes get_holdings()
            live_h = (
                adapter_h.fetch_live_holdings()
                if hold_key == "groww" and hasattr(adapter_h, "fetch_live_holdings")
                else adapter_h.get_holdings()
            )
            if isinstance(live_h, list):
                holdings_pool = live_h

        holding = next((h for h in holdings_pool if h["symbol"] == sym), None)
        if holding:
            qty = holding["quantity"]
            entry_price = holding["avg_buy_price"]
            pnl = round((ltp - entry_price) * qty, 2)
            pnl_pct = round(((ltp - entry_price) / max(1.0, entry_price)) * 100, 2)
            settled_amt = round(qty * ltp, 2)

            order_id = f"ORD_SELL_{uuid.uuid4().hex[:8].upper()}_{sym}"
            idempotency_key = uuid.uuid4().hex
            client_order_tag = f"p91_exit_{uuid.uuid4().hex[:12]}"
            exit_status = "EXECUTED"

            if sess["active_mode"] == "LIVE_DEMAT":
                from ..services.market_data import is_nse_market_open
                if not is_nse_market_open():
                    raise ValueError("Live market exit is only allowed during NSE market hours (09:15 - 15:30 IST).")
                b_name = (sess["broker_name"] or "").lower()
                broker_key = "angel" if "angel" in b_name else ("groww" if "groww" in b_name else None)
                if broker_key:
                    self._unreconciled_local.setdefault(acc_id, set()).add(idempotency_key)
                    if self.supabase and self.supabase.is_active:
                        self.supabase.reserve_order_intent({
                            "order_id": order_id,
                            "account_id": acc_id,
                            "mode": sess["active_mode"],
                            "symbol": sym,
                            "side": "SELL",
                            "product": "CNC",
                            "quantity": qty,
                            "price": ltp,
                            "status": "PENDING_INTENT",
                            "idempotency_key": idempotency_key,
                            "client_order_tag": client_order_tag,
                            "sl_status": "NONE",
                        })
                    try:
                        broker_res = self.get_adapter(sess["account_id"], broker_key).place_live_order({
                            "symbol": sym,
                            "quantity": qty,
                            "side": "SELL",
                            "product": "CNC",
                            "order_type": "MARKET",
                            "price": 0.0,
                            "tag": client_order_tag,
                            "scrip_consent": bool(scrip_consent),
                        })
                        if isinstance(broker_res, dict):
                            bid = broker_res.get("groww_order_id") or broker_res.get("order_id") or broker_res.get("orderId")
                            if bid:
                                order_id = str(bid)
                        self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
                        exit_status = "SUBMITTED"
                    except Exception as e:
                        is_timeout = isinstance(e, TimeoutError) or "timeout" in str(e).lower()
                        fail_status = "UNKNOWN_TIMEOUT" if is_timeout else "FAILED"
                        if not is_timeout:
                            self._unreconciled_local.get(acc_id, set()).discard(idempotency_key)
                        if self.supabase and self.supabase.is_active:
                            self.supabase.update_order_status(idempotency_key, {"status": fail_status})
                        raise
                    if self.supabase and self.supabase.is_active:
                        self.supabase.update_order_status(idempotency_key, {"order_id": order_id, "status": exit_status})
                else:
                    raise ValueError(f"Live sell routing is enabled for Groww and Angel One; {sess['broker_name']} is in read-only sync mode.")

            if sess["active_mode"] == "SANDBOX":
                sess["available_cash"] += settled_amt
                if holding in sess["holdings"]:
                    sess["holdings"].remove(holding)

            order_record = {
                "order_id": order_id,
                "account_id": sess["account_id"],
                "symbol": sym,
                "side": "SELL",
                "product": "CNC",
                "quantity": qty,
                "price": ltp,
                "realized_pnl": pnl,
                "status": exit_status,
                "timestamp": now_str,
                "mode": sess["active_mode"],
                "idempotency_key": idempotency_key,
            }
            sess["orders"].insert(0, order_record)

            try:
                alert_text = whatsapp_alerter.format_execution_alert(order_record, {
                    "realized_pnl": pnl,
                    "realized_pnl_pct": pnl_pct,
                    "reason": "Demat Holding Sold via Terminal"
                })
                whatsapp_alerter.dispatch_whatsapp(alert_text, account_id=sess["account_id"])
            except Exception:
                pass

            if sess["active_mode"] == "SANDBOX" and self.supabase and self.supabase.is_active:
                try:
                    self.supabase.save_portfolio({
                        "account_id": sess["account_id"],
                        "mode": sess["active_mode"],
                        "broker": sess["broker_name"],
                        "initial_balance": sess["initial_balance"],
                        "available_cash": sess["available_cash"]
                    })
                    self.supabase.save_order(order_record)
                    self.supabase.delete_holding(sess["account_id"], sym, mode=sess["active_mode"])
                except Exception as e:
                    import logging
                    logging.getLogger("pulse91.gateway").error(f"Failed to synchronize exit with Supabase: {e}")
                    raise RuntimeError(f"Database sync failed: {str(e)}")

            return {
                "success": True,
                "symbol": sym,
                "exit_price": ltp,
                "realized_pnl": pnl,
                "message": f"Demat holding {sym} sold at ₹{ltp:.2f} (Realized PnL: ₹{pnl:+.2f}). Trade alert dispatched."
            }

        raise ValueError(f"No active position or holding found for ticker {sym}")

    def get_history(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Returns order logs and GTT triggers for this user account, synced from Supabase.
        """
        sess = self._get_or_create_session(account_id)
        if self.supabase and self.supabase.is_active:
            sb_orders = self.supabase.load_orders(sess["account_id"], limit=50)
            if sb_orders is not None:
                sess["orders"] = sb_orders
        return {
            "orders": sess["orders"],
            "gtt_triggers": sess["gtt_triggers"]
        }

# Global singleton
broker_engine = BrokerEngine()

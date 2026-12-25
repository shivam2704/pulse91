"""
pulse91/backend/engines/autotrader_engine.py
Pulse91 Autonomous Quant Execution Daemon
Reverse-Engineered from NEAR agent-trader and Minervini VCP / CANSLIM Rules

Functions:
- Continuous scanner across Monday Top 15 setups
- Auto-buys at VCP Breakout Pivot with Volume expansion
- Auto-sells at Target 1 (+5.55%) or cuts loss at Stop-Loss (-2.78%)
- Dispatches instant WhatsApp notifications on EVERY Buy & Sell deal
"""

import asyncio
import datetime
import uuid
from typing import Dict, List, Any, Optional

from ..services import market_data_engine, whatsapp_alerter, supabase_service
from ..services.auth_service import is_owner_account
from ..services.market_data import is_nse_market_open
from .gateway import broker_engine
from ..quant import confluence_engine, index_scanner_engine

class AutoTraderEngine:
    def __init__(self):
        self._default_max_capital: float = 3000.0 # Scaled for ₹10k portfolio
        self._default_max_positions: int = 3
        self.index_scanner = index_scanner_engine

        # Per-account isolated configs, positions, and execution logs
        self._account_configs: Dict[str, Dict[str, Any]] = {}
        self.managed_positions: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._account_logs: Dict[str, List[Dict[str, Any]]] = {}
        self._last_cycle_meta: Dict[str, Dict[str, str]] = {}
        self.supabase = supabase_service

    @property
    def is_active(self) -> bool:
        return any(bool(cfg.get("is_active")) for cfg in self._account_configs.values())

    def hydrate_active_accounts(self) -> int:
        """Restores accounts with persisted Auto-Trader configs on server startup."""
        if not self.supabase or not self.supabase.is_active:
            return 0
        loaded = 0
        try:
            res = self.supabase.client.table("user_preferences").select("account_id, autotrader").execute()
            for row in (res.data or []):
                acc_id = row.get("account_id")
                cfg = row.get("autotrader")
                if acc_id and isinstance(cfg, dict) and cfg.get("is_active"):
                    self._account_configs[acc_id] = {
                        "is_active": True,
                        "max_capital_per_trade": float(cfg.get("max_capital_per_trade", self._default_max_capital)),
                        "max_open_positions": int(cfg.get("max_open_positions", self._default_max_positions)),
                        "notification_phone": cfg.get("notification_phone"),
                    }
                    loaded += 1
        except Exception:
            pass
        return loaded

    def _get_config(self, account_id: str) -> Dict[str, Any]:
        if account_id not in self._account_configs:
            cfg: Dict[str, Any] = {
                "is_active": False,
                "max_capital_per_trade": self._default_max_capital,
                "max_open_positions": self._default_max_positions,
                "notification_phone": None,
            }
            if self.supabase and self.supabase.is_active:
                try:
                    saved = self.supabase.get_user_preference(account_id, "autotrader")
                    if isinstance(saved, dict):
                        cfg.update({
                            "is_active": bool(saved.get("is_active", False)),
                            "max_capital_per_trade": float(saved.get("max_capital_per_trade", self._default_max_capital)),
                            "max_open_positions": int(saved.get("max_open_positions", self._default_max_positions)),
                            "notification_phone": saved.get("notification_phone"),
                        })
                except Exception:
                    pass
            self._account_configs[account_id] = cfg
        return self._account_configs[account_id]

    def _save_config(self, account_id: str) -> None:
        cfg = self._get_config(account_id)
        if self.supabase and self.supabase.is_active:
            try:
                self.supabase.set_user_preference(account_id, "autotrader", cfg)
            except Exception:
                pass

    def _add_log(self, log_entry: Dict[str, Any], account_id: Optional[str] = None):
        acc_id = account_id or "DEFAULT"
        logs = self._account_logs.setdefault(acc_id, [])
        logs.insert(0, log_entry)
        if len(logs) > 50:
            del logs[50:]
        if self.supabase and self.supabase.is_active:
            try:
                self.supabase.add_execution_log({**log_entry, "account_id": acc_id})
            except Exception:
                pass

    def _sync_with_holdings(self, account_id: Optional[str] = None):
        """Auto-registers existing Demat holdings into Auto-Trader surveillance roster with real dynamic ATR levels"""
        if not account_id:
            return
        acc_id = account_id
        overview = broker_engine.get_portfolio_overview(acc_id)
        holdings = overview.get("holdings", [])
        user_positions = self.managed_positions.setdefault(acc_id, {})
        for h in holdings:
            sym = h["symbol"].upper()
            if sym not in user_positions:
                buy = h.get("avg_buy_price", 100.0)
                try:
                    analysis = confluence_engine.evaluate_stock(sym)
                    plan = analysis.get("trade_plan", {})
                    t1 = plan.get("target_1_price") or round(buy * 1.05, 2)
                    t2 = plan.get("target_2_price") or round(buy * 1.08, 2)
                    sl = plan.get("stop_loss_price") or round(buy * 0.97, 2)
                except Exception:
                    t1 = round(buy * 1.05, 2)
                    t2 = round(buy * 1.08, 2)
                    sl = round(buy * 0.97, 2)

                self.register_position(
                    symbol=sym,
                    quantity=h["quantity"],
                    entry_price=buy,
                    target_1=t1,
                    target_2=t2,
                    stop_loss=sl,
                    account_id=acc_id,
                    auto_exit=False
                )

    def get_status(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        if not account_id:
            return {
                "is_active": False,
                "max_capital_per_trade": self._default_max_capital,
                "max_open_positions": self._default_max_positions,
                "active_managed_count": 0,
                "notification_phone": None,
                "managed_positions": [],
                "recent_logs": []
            }
        acc_id = account_id
        cfg = self._get_config(acc_id)
        self._sync_with_holdings(acc_id)
        user_positions = self.managed_positions.get(acc_id, {})
        detailed_positions = []
        for sym, pos in user_positions.items():
            ltp = market_data_engine.get_live_price(sym, fallback_price=pos["entry_price"])
            if not ltp or ltp <= 0:
                ltp = pos["entry_price"]
            entry = pos["entry_price"]
            t1 = pos["target_1"]
            sl = pos["stop_loss"]
            pnl = round((ltp - entry) * pos["quantity"], 2)
            pnl_pct = round(((ltp - entry) / (entry or 1)) * 100, 2)
            dist_to_t1 = round(((t1 - ltp) / ltp) * 100, 2)
            dist_to_sl = round(((ltp - sl) / ltp) * 100, 2)

            if dist_to_t1 <= 0.8:
                health = "NEAR_TARGET"
            elif dist_to_sl <= 0.8:
                health = "NEAR_STOP_LOSS"
            else:
                health = "MONITORING"

            detailed_positions.append({
                **pos,
                "current_ltp": ltp,
                "unrealized_pnl": pnl,
                "unrealized_pnl_pct": pnl_pct,
                "dist_to_target_pct": dist_to_t1,
                "dist_to_sl_pct": dist_to_sl,
                "health": health
            })

        return {
            "is_active": cfg["is_active"],
            "max_capital_per_trade": cfg["max_capital_per_trade"],
            "max_open_positions": cfg["max_open_positions"],
            "active_managed_count": len(user_positions),
            "notification_phone": cfg.get("notification_phone"),
            "managed_positions": detailed_positions,
            "recent_logs": self._account_logs.get(acc_id, [])[:10],
            "last_cycle_at": self._last_cycle_meta.get(acc_id, {}).get("at"),
            "last_cycle_mode": self._last_cycle_meta.get(acc_id, {}).get("mode"),
        }

    def toggle(self, active: Optional[bool] = None, account_id: Optional[str] = None) -> bool:
        acc_id = account_id or "DEFAULT"
        cfg = self._get_config(acc_id)
        if active is not None:
            cfg["is_active"] = bool(active)
        else:
            cfg["is_active"] = not cfg["is_active"]
        if cfg["is_active"]:
            self._sync_with_holdings(acc_id)
        self._save_config(acc_id)
        return cfg["is_active"]

    def set_config(
        self,
        max_capital: Optional[float] = None,
        max_positions: Optional[int] = None,
        phone: Optional[str] = None,
        account_id: Optional[str] = None,
    ):
        acc_id = account_id or "DEFAULT"
        cfg = self._get_config(acc_id)
        if max_capital is not None:
            cfg["max_capital_per_trade"] = float(max_capital)
        if max_positions is not None:
            cfg["max_open_positions"] = int(max_positions)
        if phone is not None:
            cfg["notification_phone"] = phone
            whatsapp_alerter.set_config(phone=phone, account_id=acc_id)
        self._save_config(acc_id)

    def register_position(
        self,
        symbol: str,
        quantity: int,
        entry_price: float,
        target_1: float,
        stop_loss: float,
        target_2: Optional[float] = None,
        account_id: Optional[str] = None,
        auto_exit: bool = True
    ):
        """
        Registers a position into the autonomous quant daemon for continuous monitoring
        and automatic exit upon reaching Target 1 (+5.55%) or Stop Loss (-2.78%).
        """
        if not account_id:
            import uuid
            acc_id = f"GUEST_{uuid.uuid4().hex[:8].upper()}"
        else:
            acc_id = account_id
        sym = symbol.upper()
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_positions = self.managed_positions.setdefault(acc_id, {})
        user_positions[sym] = {
            "symbol": sym,
            "quantity": quantity,
            "entry_price": entry_price,
            "target_1": target_1,
            "target_2": target_2 or round(entry_price * 1.0888, 2),
            "stop_loss": stop_loss,
            "entry_time": now_str,
            "auto_exit": auto_exit
        }

    def unregister_position(self, symbol: str, account_id: Optional[str] = None):
        """
        Removes a position when squared off manually.
        """
        if not account_id:
            return
        acc_id = account_id
        if acc_id in self.managed_positions:
            self.managed_positions[acc_id].pop(symbol.upper(), None)

    async def run_cycle(self, account_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Executes one evaluation cycle off the event loop so sync broker/market I/O never blocks FastAPI/WS.
        """
        return await asyncio.to_thread(self._run_cycle_sync, account_id)

    def _run_cycle_sync(self, target_account_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Synchronous per-account evaluation cycle:
        1. Checks exit triggers (Target 1 / Stop Loss) for active positions
        2. Checks entry triggers (VCP Breakout Pivots) for Monday Top 15 setups
        Strictly observes NSE market hours (09:15 - 15:30 IST).
        """
        if not is_nse_market_open():
            return []

        if target_account_id:
            account_ids = [target_account_id]
        else:
            account_ids = [aid for aid, cfg in list(self._account_configs.items()) if cfg.get("is_active")]

        if not account_ids:
            return []

        events: List[Dict[str, Any]] = []
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        now_str = datetime.datetime.now(ist_tz).strftime("%Y-%m-%d %H:%M:%S IST")
        cycle_mode = "Manual" if target_account_id else "Auto"

        for acc_id in account_ids:
            self._last_cycle_meta[acc_id] = {"at": now_str, "mode": cycle_mode}
            overview = broker_engine.get_portfolio_overview(acc_id)
            if overview.get("mode") == "LIVE_DEMAT" and not is_owner_account(acc_id):
                continue
            cfg = self._get_config(acc_id)
            self._sync_with_holdings(acc_id)
            user_positions = self.managed_positions.setdefault(acc_id, {})

            # 1. EVALUATE EXITS
            positions_to_exit = []
            for sym, pos in list(user_positions.items()):
                if not pos.get("auto_exit", False):
                    continue
                ltp = market_data_engine.get_live_price(sym)
                if not ltp or ltp <= 0:
                    continue
                entry_price = pos["entry_price"]
                t1 = pos["target_1"]
                sl = pos["stop_loss"]
                qty = pos["quantity"]

                if ltp >= t1 or ltp <= sl:
                    is_t1 = ltp >= t1
                    pnl = round((ltp - entry_price) * qty, 2)
                    pnl_pct = round(((ltp - entry_price) / max(0.01, entry_price)) * 100, 2)
                    order_rec = {
                        "symbol": sym,
                        "side": "SELL",
                        "quantity": qty,
                        "price": ltp,
                        "product": "CNC",
                        "mode": overview.get("mode", "SANDBOX"),
                        "timestamp": now_str,
                    }
                    extra = {
                        "realized_pnl": pnl,
                        "realized_pnl_pct": pnl_pct,
                        "reason": f"🎯 Target 1 Achieved (+{pnl_pct}%)" if is_t1 else f"🛑 Stop-Loss Triggered ({pnl_pct}%)",
                    }
                    try:
                        broker_engine.place_order({
                            "symbol": sym,
                            "quantity": qty,
                            "side": "SELL",
                            "product": "CNC",
                        }, account_id=acc_id)
                    except Exception as e:
                        print("Broker sell error:", e)
                        continue

                    alert_text = whatsapp_alerter.format_execution_alert(order_rec, extra)
                    whatsapp_alerter.dispatch_whatsapp(alert_text, cfg.get("notification_phone"), account_id=acc_id)

                    log_entry = {
                        "id": f"LOG_{uuid.uuid4().hex[:8]}_{sym}",
                        "timestamp": now_str,
                        "symbol": sym,
                        "action": "SELL",
                        "reason": (
                            f"Target 1 Hit at ₹{ltp:.2f} (Realized PnL: ₹{pnl:+,.2f})"
                            if is_t1
                            else f"Stop-Loss Cut at ₹{ltp:.2f} (Realized PnL: ₹{pnl:+,.2f})"
                        ),
                        "quantity": qty,
                        "price": ltp,
                        "status": "FILLED",
                        "whatsapp_notified": True,
                    }
                    self._add_log(log_entry, account_id=acc_id)
                    positions_to_exit.append(sym)
                    events.append(log_entry)

            for sym in positions_to_exit:
                user_positions.pop(sym, None)

            # 2. EVALUATE ENTRIES (MINERVINI VCP PIVOT BREAKOUTS)
            max_positions = int(cfg.get("max_open_positions", self._default_max_positions))
            max_cap = float(cfg.get("max_capital_per_trade", self._default_max_capital))
            if len(user_positions) < max_positions:
                top_scan = self.index_scanner.run_monday_8am_scan()
                candidates = top_scan.get("picks") or top_scan.get("rankings") or []
                for pick in candidates[:5]:
                    sym = pick["symbol"]
                    if sym in user_positions:
                        continue
                    ltp = pick["ltp"]
                    if not ltp or ltp <= 0:
                        continue
                    vcp = pick.get("minervini_vcp", {})
                    pivot = vcp.get("pivot_buy_point", ltp * 1.01)
                    t1 = pick["trade_plan"]["target_1_price"]
                    sl = pick["trade_plan"]["stop_loss_price"]

                    if ltp >= pivot * 0.998 and pick["confluence_score"] >= 90.0:
                        qty = max(1, int(max_cap // ltp))
                        try:
                            broker_engine.place_order({
                                "symbol": sym,
                                "quantity": qty,
                                "side": "BUY",
                                "product": "CNC",
                                "price": ltp,
                                "sl_price": sl,
                                "target_price": t1,
                            }, account_id=acc_id)
                        except Exception as e:
                            print(f"Auto-buy execution skipped for {sym}:", e)
                            continue

                        self.register_position(
                            symbol=sym,
                            quantity=qty,
                            entry_price=ltp,
                            target_1=t1,
                            target_2=pick["trade_plan"]["target_2_price"],
                            stop_loss=sl,
                            account_id=acc_id,
                            auto_exit=True,
                        )

                        order_rec = {
                            "symbol": sym,
                            "side": "BUY",
                            "quantity": qty,
                            "price": ltp,
                            "product": "CNC",
                            "mode": broker_engine.get_portfolio_overview(acc_id).get("mode", "SANDBOX"),
                            "timestamp": now_str,
                        }
                        extra = {
                            "target_1": t1,
                            "stop_loss": sl,
                            "risk_reward": pick["trade_plan"]["risk_reward_ratio"],
                        }
                        alert_text = whatsapp_alerter.format_execution_alert(order_rec, extra)
                        whatsapp_alerter.dispatch_whatsapp(alert_text, cfg.get("notification_phone"), account_id=acc_id)

                        log_entry = {
                            "id": f"LOG_{uuid.uuid4().hex[:8]}_{sym}",
                            "timestamp": now_str,
                            "symbol": sym,
                            "action": "BUY",
                            "reason": f"VCP Breakout Pivot ₹{pivot:.2f} triggered (Confluence: {pick['confluence_score']}/100)",
                            "quantity": qty,
                            "price": ltp,
                            "status": "FILLED",
                            "whatsapp_notified": True,
                        }
                        self._add_log(log_entry, account_id=acc_id)
                        events.append(log_entry)

                        if len(user_positions) >= max_positions:
                            break

        return events

# Global singleton
autotrader_engine = AutoTraderEngine()

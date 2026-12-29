"""
pulse91/core/routers/trade_router.py
API endpoints for 1-Click Order Execution, GTT Triggers, and Square-Off.
Secured with cryptographic user isolation via Supabase Auth tokens.
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from ..brokers import broker_engine, autotrader_engine
from ..quant import confluence_engine
from ..models import OrderPayload, ExitPayload
from ..services.auth_service import get_current_user_id, require_owner_for_live

router = APIRouter(prefix="/api/v1/trade", tags=["Order Execution & Risk"])

class AutoTraderConfigPayload(BaseModel):
    is_active: Optional[bool] = None
    max_capital_per_trade: Optional[float] = None
    max_open_positions: Optional[int] = None
    notification_phone: Optional[str] = None

@router.post("/order")
def execute_order(
    payload: OrderPayload,
    account_id: str = Depends(get_current_user_id)
):
    """
    Executes a 1-click buy or sell order into Demat/Sandbox.
    Guarantees isolation to the authenticated user's portfolio and cash ledger.
    Automatically registers with the autonomous quant daemon for Target/Stop-Loss execution.
    Automatically dispatches WhatsApp execution notification.
    """
    try:
        res = broker_engine.place_order(payload.model_dump(), account_id=account_id)
        sym = payload.symbol.upper()
        if payload.side.upper() == "BUY" and not res.get("idempotent_replay"):
            price = res["order"]["price"]
            if payload.sl_price and payload.target_price:
                sl = payload.sl_price
                t1 = payload.target_price
            else:
                try:
                    plan = confluence_engine.evaluate_stock(sym).get("trade_plan", {})
                    sl = payload.sl_price or plan.get("stop_loss_price") or round(price * 0.97, 2)
                    t1 = payload.target_price or plan.get("target_1_price") or round(price * 1.05, 2)
                except Exception:
                    sl = payload.sl_price or round(price * 0.97, 2)
                    t1 = payload.target_price or round(price * 1.05, 2)
            order_rec = res["order"]
            is_pending_fill = (
                order_rec.get("status") == "SUBMITTED"
                or order_rec.get("order_session") == "AMO_PENDING"
            )
            autotrader_engine.register_position(
                symbol=sym,
                quantity=payload.quantity,
                entry_price=price,
                target_1=t1,
                stop_loss=sl,
                account_id=account_id,
                auto_exit=True,
                pending_fill=is_pending_fill,
                order_id=order_rec.get("order_id"),
                product=payload.product.upper(),
                sl_order_id=order_rec.get("sl_order_id"),
            )
        else:
            autotrader_engine.unregister_position(sym, account_id=account_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/exit")
def square_off_position(
    payload: ExitPayload,
    account_id: str = Depends(get_current_user_id)
):
    """
    Squares off an active open position or Demat holding at market price for this user.
    Automatically books realized PnL and dispatches WhatsApp notification.
    """
    try:
        sym_u = payload.symbol.upper()
        pos_meta = (autotrader_engine.managed_positions.get(account_id) or {}).get(sym_u)
        if pos_meta and pos_meta.get("gtt_id"):
            try:
                adapter = broker_engine.get_adapter(account_id, "angel")
                if hasattr(adapter, "cancel_gtt_rule"):
                    adapter.cancel_gtt_rule(str(pos_meta["gtt_id"]), sym_u)
            except Exception:
                pass
        res = broker_engine.exit_position(
            payload.symbol,
            account_id=account_id,
            scrip_consent=payload.scrip_consent,
        )
        autotrader_engine.unregister_position(payload.symbol, account_id=account_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/history")
def get_order_history(account_id: str = Depends(get_current_user_id)):
    """
    Returns full order logs and executions isolated to this user account.
    """
    return broker_engine.get_history(account_id=account_id)


@router.get("/analytics")
def get_trade_analytics(
    mode: Optional[str] = None,
    account_id: str = Depends(get_current_user_id),
):
    """
    Computes FIFO-matched closed-trade journal, win rate, profit factor & equity curve
    strictly isolated by authenticated account_id and trading mode.
    """
    from ..services.analytics_service import compute_fifo_trade_analytics

    history = broker_engine.get_history(account_id=account_id)
    orders = history.get("orders") or []
    active_mode = (mode or broker_engine.get_portfolio_overview(account_id).get("mode") or "SANDBOX").upper()
    analytics = compute_fifo_trade_analytics(orders, target_mode=active_mode)
    return {"success": True, "mode": active_mode, **analytics}

@router.get("/autotrader/status")
def get_autotrader_status(account_id: str = Depends(get_current_user_id)):
    """
    Returns live autonomous quant execution state, managed positions, and recent logs for this user.
    """
    return autotrader_engine.get_status(account_id=account_id)

@router.post("/autotrader/toggle")
def toggle_autotrader(
    payload: Optional[AutoTraderConfigPayload] = None,
    account_id: str = Depends(get_current_user_id)
):
    """
    Toggles the autonomous execution daemon on/off (requires authenticated user).
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to control Auto-Trader.")
    if broker_engine.get_portfolio_overview(account_id).get("mode") == "LIVE_DEMAT":
        require_owner_for_live(account_id)
    active_state = payload.is_active if payload else None
    new_state = autotrader_engine.toggle(active_state, account_id=account_id)
    return {
        "success": True,
        "is_active": new_state,
        "status": autotrader_engine.get_status(account_id=account_id)
    }

@router.post("/autotrader/config")
def update_autotrader_config(
    payload: AutoTraderConfigPayload,
    account_id: str = Depends(get_current_user_id)
):
    """
    Updates Auto-Trader max capital per trade and max open positions (requires authenticated user).
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to modify Auto-Trader configuration.")
    if broker_engine.get_portfolio_overview(account_id).get("mode") == "LIVE_DEMAT":
        require_owner_for_live(account_id)
    if payload.max_capital_per_trade is not None and payload.max_capital_per_trade < 100:
        raise HTTPException(status_code=400, detail="Max capital per trade must be at least ₹100.")
    if payload.max_open_positions is not None and (payload.max_open_positions < 1 or payload.max_open_positions > 25):
        raise HTTPException(status_code=400, detail="Max open positions must be between 1 and 25.")
    autotrader_engine.set_config(
        max_capital=payload.max_capital_per_trade,
        max_positions=payload.max_open_positions,
        phone=payload.notification_phone,
        account_id=account_id,
    )
    return {
        "success": True,
        "status": autotrader_engine.get_status(account_id=account_id)
    }

@router.post("/kill-switch/reset")
def reset_kill_switch(account_id: str = Depends(get_current_user_id)):
    """
    Clears the AutoTrader safety kill switch for the authenticated user account.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to reset Auto-Trader kill switch.")
    if broker_engine.get_portfolio_overview(account_id).get("mode") == "LIVE_DEMAT":
        require_owner_for_live(account_id)
    res = broker_engine.reset_kill_switch(account_id)
    return {
        "success": True,
        **res,
        "status": autotrader_engine.get_status(account_id=account_id),
    }


@router.post("/autotrader/cycle")
async def trigger_autotrader_cycle(account_id: str = Depends(get_current_user_id)):
    """
    Manually triggers one quant execution cycle (requires authenticated user).
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to run Auto-Trader cycles.")
    if broker_engine.get_portfolio_overview(account_id).get("mode") == "LIVE_DEMAT":
        require_owner_for_live(account_id)
    events = await autotrader_engine.run_cycle(account_id=account_id)
    return {
        "success": True,
        "events_count": len(events),
        "events": events,
        "status": autotrader_engine.get_status(account_id=account_id)
    }

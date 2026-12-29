"""
pulse91/core/routers/demat_router.py
API endpoints for Live Demat Portfolio, Funds, and Sandbox Mode Switching.
Protected with Supabase Auth cryptographic multi-tenant isolation.
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel
from typing import Optional
from ..brokers import broker_engine
from ..models import ModeSwitchPayload as SwitchModeRequest, BrokerConnectPayload as ConnectBrokerRequest
from ..services.auth_service import get_current_user_id, require_owner_for_live
from ..services.market_data import is_nse_market_open

router = APIRouter(prefix="/api/v1/demat", tags=["Demat & Broker Gateway"])

@router.post("/connect")
def connect_user_broker(
    payload: ConnectBrokerRequest,
    account_id: str = Depends(get_current_user_id)
):
    """
    Connects a user's personal broker credentials (Groww, DhanHQ, Zerodha, AngelOne),
    authenticates with the broker's official API, and synchronizes their Demat portfolio.
    Guarantees isolation to the user's specific account_id.
    """
    # Always bind strictly to authenticated account_id from JWT/session (never trust payload.account_id)
    user_account = account_id
    if user_account.startswith("GUEST_"):
        raise HTTPException(
            status_code=401,
            detail="Authentication required: Please sign in or create an account to securely connect a real Demat broker."
        )
    require_owner_for_live(user_account)
    broker_upper = payload.broker.upper()
    try:
        if broker_upper == "GROWW":
            if not payload.api_key or not (payload.api_secret or payload.totp_secret):
                raise ValueError("Groww requires API Key and either API Secret or TOTP Secret.")
            adapter = broker_engine.get_adapter(user_account, "groww")
            adapter.api_key = payload.api_key
            adapter.secret = payload.api_secret
            adapter.totp_secret = payload.totp_secret
            adapter.access_token = None
            adapter.client = None
            client = adapter.get_client()
            holdings = client.get_holdings_for_user(timeout=5)
            broker_engine.set_mode("LIVE_DEMAT", "Groww", account_id=user_account)
            broker_engine.save_broker_connection(user_account, {
                "broker": "GROWW",
                "api_key": payload.api_key,
                "api_secret": payload.api_secret,
                "totp_secret": payload.totp_secret
            })
            raw_h = holdings.get("holdings", []) if isinstance(holdings, dict) else []
            return {
                "success": True,
                "message": f"Successfully connected to Groww! Found {len(raw_h)} Demat holdings.",
                "broker": "Groww",
                "holdings_count": len(raw_h)
            }

        elif broker_upper in ["DHAN", "DHANHQ"]:
            c_id = payload.client_id or payload.api_key
            token = payload.access_token or payload.api_secret
            if not c_id or not token:
                raise ValueError("DhanHQ requires Client ID and Access Token.")
            adapter = broker_engine.get_adapter(user_account, "dhan")
            adapter.client_id = c_id
            adapter.access_token = token
            adapter.client = None
            holdings = adapter.get_holdings()
            broker_engine.set_mode("LIVE_DEMAT", "DhanHQ", account_id=user_account)
            broker_engine.save_broker_connection(user_account, {
                "broker": "DHANHQ",
                "client_id": c_id,
                "access_token": token
            })
            return {
                "success": True,
                "message": f"Successfully connected to DhanHQ! Found {len(holdings)} Demat holdings.",
                "broker": "DhanHQ",
                "holdings_count": len(holdings)
            }

        elif broker_upper in ["ZERODHA", "KITE"]:
            key = payload.api_key
            secret = payload.api_secret
            token = payload.access_token
            if not key or not (token or secret):
                raise ValueError("Zerodha requires Kite API Key and Access Token (or API Secret).")
            adapter = broker_engine.get_adapter(user_account, "zerodha")
            adapter.api_key = key
            adapter.api_secret = secret
            adapter.access_token = token
            adapter.client = None
            holdings = adapter.get_holdings()
            broker_engine.set_mode("LIVE_DEMAT", "Zerodha", account_id=user_account)
            broker_engine.save_broker_connection(user_account, {
                "broker": "ZERODHA",
                "api_key": key,
                "api_secret": secret,
                "access_token": token
            })
            return {
                "success": True,
                "message": f"Successfully connected to Zerodha Kite! Found {len(holdings)} Demat holdings.",
                "broker": "Zerodha",
                "holdings_count": len(holdings)
            }

        elif broker_upper in ["ANGEL", "ANGELONE"]:
            key = payload.api_key
            c_code = payload.client_id or payload.account_id
            pin = payload.pin or payload.api_secret
            totp = payload.totp_secret
            if not key or not c_code or not pin or not totp:
                raise ValueError("Angel One requires API Key, Client Code, PIN, and TOTP.")
            adapter = broker_engine.get_adapter(user_account, "angel")
            adapter.api_key = key
            adapter.client_code = c_code
            adapter.pin = pin
            adapter.totp_secret = totp
            adapter.client = None
            holdings = adapter.get_holdings()
            broker_engine.set_mode("LIVE_DEMAT", "AngelOne", account_id=user_account)
            broker_engine.save_broker_connection(user_account, {
                "broker": "ANGELONE",
                "api_key": key,
                "client_id": c_code,
                "pin": pin,
                "totp_secret": totp
            })
            return {
                "success": True,
                "message": f"Successfully connected to Angel One SmartAPI! Found {len(holdings)} Demat holdings.",
                "broker": "AngelOne",
                "holdings_count": len(holdings)
            }
        else:
            raise ValueError(f"Unsupported broker: {payload.broker}. Supported: Groww, DhanHQ, Zerodha, AngelOne")

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Broker Authentication Failed: {str(e)}")

@router.post("/disconnect")
def disconnect_user_broker(account_id: str = Depends(get_current_user_id)):
    """
    Disconnects the active broker and resets the session to Sandbox mode for this user.
    """
    broker_engine.set_mode("SANDBOX", "Pulse91 Sandbox Broker", account_id=account_id)
    broker_engine.clear_broker_connection(account_id)
    return {
        "success": True,
        "message": "Disconnected broker account. Switched to Sandbox mode.",
        "mode": "SANDBOX"
    }

@router.post("/reset")
def reset_sandbox_demat(
    amount: float = 10000.0,
    account_id: str = Depends(get_current_user_id)
):
    """
    Resets the Sandbox Demat to virtual capital for this specific user (bounded ₹100 - ₹1 Cr).
    """
    if amount < 100.0 or amount > 10_000_000.0:
        raise HTTPException(status_code=400, detail="Sandbox reset amount must be between ₹100 and ₹1,00,00,000.")
    overview = broker_engine.reset_sandbox(initial_capital=amount, account_id=account_id)
    return {
        "success": True,
        "message": f"Sandbox Demat reset to ₹{amount:,.2f} virtual capital.",
        "portfolio": overview
    }

@router.get("/overview")
def get_demat_portfolio(account_id: str = Depends(get_current_user_id)):
    """
    Returns live Demat portfolio overview: Total Net Worth, Available Cash,
    Holdings, Open Positions, and Realized/Unrealized PnL isolated to the requesting user.
    """
    return {
        "success": True,
        "portfolio": broker_engine.get_portfolio_overview(account_id=account_id)
    }


@router.get("/depth/{symbol}")
def get_market_depth(
    symbol: str,
    refresh: bool = Query(default=False),
    account_id: str = Depends(get_current_user_id),
):
    """
    Returns broker-aware 5-level Bid/Ask Market Depth for the requesting user's connected broker.
    Does not call holdings/funds endpoints to avoid broker rate limits.
    """
    raw_sym = str(symbol or "").upper().replace(".NS", "").replace(".BO", "").strip()
    clean_sym = raw_sym.rsplit("-", 1)[0] if raw_sym.endswith(("-EQ", "-BE", "-BZ", "-SM", "-ST")) else raw_sym
    market_open = is_nse_market_open()
    sess = broker_engine._get_or_create_session(account_id)
    mode = str(sess.get("active_mode") or "SANDBOX").upper()
    broker_name = str(sess.get("broker_name") or "Pulse91 Sandbox Broker")

    if mode != "LIVE_DEMAT":
        return {
            "success": True,
            "available": False,
            "mode": "SANDBOX",
            "broker": "SANDBOX",
            "symbol": clean_sym,
            "is_market_open": market_open,
            "reason": "Connect a live broker (Angel One supported for live 5-level depth) to view real Bid/Ask order book.",
        }

    if "angel" in broker_name.lower():
        adapter = broker_engine.get_adapter(account_id, "angel")
        depth = adapter.get_market_depth(clean_sym, force_refresh=refresh)
        return {
            "success": True,
            "mode": "LIVE_DEMAT",
            **depth,
        }

    return {
        "success": True,
        "available": False,
        "mode": "LIVE_DEMAT",
        "broker": broker_name,
        "symbol": clean_sym,
        "is_market_open": market_open,
        "reason": f"5-level Market Depth API is not wired for {broker_name} yet. Currently live depth is supported for Angel One.",
    }

@router.post("/mode")
def switch_demat_mode(
    payload: SwitchModeRequest,
    account_id: str = Depends(get_current_user_id)
):
    """
    Toggles between Sandbox (₹10k Virtual Demat) and Live Demat broker connection.
    Guards against activating LIVE_DEMAT without valid authenticated credentials.
    """
    try:
        if payload.mode.upper() == "LIVE_DEMAT":
            if account_id.startswith("GUEST_"):
                raise HTTPException(
                    status_code=401,
                    detail="Authentication required: Please sign in or create an account to activate Live Demat mode."
                )
            require_owner_for_live(account_id)
            b_name = (payload.broker or "Groww").upper()
            if "GROWW" in b_name:
                adapter = broker_engine.get_adapter(account_id, "groww")
                if not adapter.api_key:
                    raise ValueError("Groww is not authenticated. Please connect your API Key & Secret via 'Connect Broker'.")
            elif "DHAN" in b_name:
                adapter = broker_engine.get_adapter(account_id, "dhan")
                if not adapter.client_id or not adapter.access_token:
                    raise ValueError("DhanHQ is not authenticated. Please connect your Client ID & Access Token via 'Connect Broker'.")
            elif "ZERODHA" in b_name or "KITE" in b_name:
                adapter = broker_engine.get_adapter(account_id, "zerodha")
                if not adapter.api_key:
                    raise ValueError("Zerodha is not authenticated. Please connect your Kite API credentials via 'Connect Broker'.")
            elif "ANGEL" in b_name:
                adapter = broker_engine.get_adapter(account_id, "angel")
                if not (adapter.api_key and adapter.client_code and adapter.pin and adapter.totp_secret):
                    raise ValueError("Angel One is not authenticated. Please connect your SmartAPI credentials via 'Connect Broker'.")

        res = broker_engine.set_mode(payload.mode, payload.broker or "Groww", account_id=account_id)
        return {"success": True, **res}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

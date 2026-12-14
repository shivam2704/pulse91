"""
pulse91/core/routers/watchlist_router.py
API endpoints for Personal Watchlist & Smart Telegram Alert Triggers.
Strictly isolated per authenticated account_id.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from ..services.auth_service import get_current_user_id
from ..services.watchlist_service import watchlist_service

router = APIRouter(prefix="/api/v1/watchlist", tags=["Personal Watchlist"])


class WatchlistAddRequest(BaseModel):
    symbol: str
    alert_on_pivot: bool = True
    alert_on_score: bool = True
    min_score: float = 80.0


@router.get("")
def get_my_watchlist(account_id: str = Depends(get_current_user_id)):
    """Returns the authenticated user's watchlist (empty for guests)."""
    items = watchlist_service.list_watchlist(account_id, enrich=True)
    return {
        "success": True,
        "requires_auth": account_id.startswith("GUEST_"),
        "items": items,
    }


@router.post("")
def add_to_watchlist(
    req: WatchlistAddRequest,
    account_id: str = Depends(get_current_user_id),
):
    """Adds or updates a symbol in the authenticated user's watchlist."""
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to save Personal Watchlist & Telegram alerts.")
    try:
        item = watchlist_service.add_symbol(
            account_id=account_id,
            symbol=req.symbol,
            alert_on_pivot=req.alert_on_pivot,
            alert_on_score=req.alert_on_score,
            min_score=req.min_score,
        )
        return {"success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.delete("/{symbol}")
def remove_from_watchlist(
    symbol: str,
    account_id: str = Depends(get_current_user_id),
):
    """Removes a symbol from the authenticated user's watchlist."""
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to modify Personal Watchlist.")
    watchlist_service.remove_symbol(account_id=account_id, symbol=symbol)
    return {"success": True, "symbol": symbol.upper()}

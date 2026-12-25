"""
pulse91/core/services/auth_service.py
FastAPI Authentication & Multi-Tenant Dependency.
Validates Supabase JWT Bearer tokens for registered users.
For unauthenticated guests, provisions unique 1-hour sliding cookie IDs (GUEST_XXXX)
guaranteeing complete Demat sandbox isolation across concurrent anonymous users.
"""

from fastapi import Request, Header, HTTPException
from typing import Optional
import os
import hmac
import hashlib
import uuid
from .supabase_service import supabase_service

_GUEST_SECRET = (
    os.getenv("GUEST_SIGNING_SECRET")
    or os.getenv("BROKER_ENCRYPTION_KEY")
    or os.urandom(32).hex()
).encode("utf-8")
_IS_PROD = os.getenv("ENV", "").lower() == "production"


def sign_guest_id(raw_id: Optional[str] = None) -> str:
    base = (raw_id or f"GUEST_{uuid.uuid4().hex[:8].upper()}").split(".")[0]
    sig = hmac.new(_GUEST_SECRET, base.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
    return f"{base}.{sig}"


def verify_guest_id(candidate: Optional[str]) -> Optional[str]:
    if not candidate:
        return None
    clean = str(candidate).strip()
    if not clean.startswith("GUEST_") or len(clean) > 64:
        return None
    if "." in clean:
        base, sig = clean.rsplit(".", 1)
        expected = hmac.new(_GUEST_SECRET, base.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
        if hmac.compare_digest(sig, expected):
            return clean
        return None
    # Allow unsigned GUEST_* only in non-production (dev/pytest)
    return clean if not _IS_PROD else None


def is_owner_account(account_id: Optional[str]) -> bool:
    """
    Optional single-owner gate for live broker / live AutoTrader execution.
    Checked strictly against the JWT-verified account_id (never client headers/metadata).
    - When OWNER_ACCOUNT_ID is set: restricts live trading to that single owner account.
    - When OWNER_ACCOUNT_ID is unset: any authenticated (non-guest) user can connect
      and trade their own isolated Demat account.
    """
    if not account_id or str(account_id).startswith("GUEST_"):
        return False
    owner_id = (os.getenv("OWNER_ACCOUNT_ID") or "").strip()
    if owner_id:
        return hmac.compare_digest(str(account_id), owner_id)
    return True


def require_owner_for_live(account_id: Optional[str]) -> None:
    if not is_owner_account(account_id):
        raise HTTPException(
            status_code=403,
            detail="Live broker execution is restricted to the platform owner account. Other users are limited to Sandbox paper trading.",
        )


async def get_current_user_id(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_guest_id: Optional[str] = Header(None)
) -> str:
    """
    1. If Authorization Bearer token is present:
       Strictly validates Supabase JWT and raises 401 on invalid/expired tokens.
    2. Otherwise:
       Extracts verified guest ID from request.state, X-Guest-ID, or cookie.
    """
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split("Bearer ", 1)[1].strip()
        if not token or not supabase_service.is_active or not supabase_service.client:
            raise HTTPException(status_code=401, detail="Authentication service unavailable or token missing.")
        try:
            user_res = supabase_service.client.auth.get_user(token)
            if user_res and user_res.user:
                return str(user_res.user.id)
        except Exception:
            pass
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")

    # 2. Extract verified guest identity
    for cand in (getattr(request.state, "guest_id", None), x_guest_id, request.cookies.get("pulse91_guest_id")):
        verified = verify_guest_id(cand)
        if verified:
            return verified

    return sign_guest_id()

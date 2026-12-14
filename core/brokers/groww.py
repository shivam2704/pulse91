"""
pulse91/backend/engines/groww_adapter.py
Live Groww Trade API Integration using official growwapi SDK
"""

import os
import time
import logging
from typing import Dict, List, Any, Optional
from growwapi import GrowwAPI

logger = logging.getLogger("pulse91.groww")


class GrowwTradeApiAdapter:
    def __init__(self):
        # Read securely from local environment variables only (never hardcoded in source!)
        self.api_key: Optional[str] = os.getenv("GROWW_API_KEY")
        self.secret: Optional[str] = os.getenv("GROWW_API_SECRET")
        self.totp_secret: Optional[str] = os.getenv("GROWW_TOTP_SECRET")
        self.access_token: Optional[str] = None
        self.token_expiry: float = 0
        self.client: Optional[GrowwAPI] = None
        self.last_known_holdings: List[Dict[str, Any]] = []
        self.last_known_cash: float = 0.0
        self.session_expired: bool = False
        self.last_auth_error: Optional[str] = None

    @staticmethod
    def _extract_token(resp: Any) -> Optional[str]:
        if isinstance(resp, str) and resp.strip():
            return resp.strip()
        if isinstance(resp, dict):
            for key in ("token", "access_token", "jwt"):
                val = resp.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            data = resp.get("data")
            if isinstance(data, dict):
                for key in ("token", "access_token"):
                    val = data.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
        return None

    def get_client(self) -> GrowwAPI:
        """Initializes or refreshes the live authenticated GrowwAPI client (supports TOTP auto-rotation or Approval secret)."""
        if not self.api_key or not (self.secret or self.totp_secret):
            raise ValueError("Groww credentials not set. Please connect your API Key and Secret (or TOTP Secret) via 'Connect Broker'.")
        now = time.time()
        if not self.client or not self.access_token or now >= self.token_expiry:
            try:
                if self.totp_secret:
                    import pyotp
                    totp_code = pyotp.TOTP(self.totp_secret.strip()).now()
                    raw_resp = GrowwAPI.get_access_token(api_key=self.api_key, totp=totp_code)
                else:
                    raw_resp = GrowwAPI.get_access_token(api_key=self.api_key, secret=self.secret)
                token = self._extract_token(raw_resp)
                if not token:
                    raise ValueError("Groww did not return a valid session token.")
                self.access_token = token
                self.token_expiry = now + (20 * 3600)  # Valid for 20 hours
                self.client = GrowwAPI(token)
                self.session_expired = False
                self.last_auth_error = None
            except Exception as e:
                err_msg = str(e)
                self.session_expired = True
                self.last_auth_error = "Groww API key/session expired. Please re-approve or reconnect." if ("401" in err_msg or "403" in err_msg or "expired" in err_msg.lower() or "unauthorized" in err_msg.lower()) else err_msg
                logger.warning(f"Groww token refresh error: {err_msg}")
                raise ValueError(self.last_auth_error) from e
        return self.client

    def fetch_live_holdings(self) -> List[Dict[str, Any]]:
        """Fetches live Demat holdings directly from Groww account."""
        try:
            client = self.get_client()
            res = client.get_holdings_for_user(timeout=5)
            raw_holdings = res.get("holdings", []) if isinstance(res, dict) else []
            
            cleaned = []
            for h in raw_holdings:
                qty = float(h.get("quantity") or 0)
                if qty <= 0:
                    continue
                sym = h.get("trading_symbol", "").upper()
                avg_price = float(h.get("average_price") or 0)
                cleaned.append({
                    "symbol": sym,
                    "company_name": f"{sym} Ltd",
                    "quantity": int(qty) if qty.is_integer() else qty,
                    "avg_buy_price": avg_price,
                    "invested_value": round(avg_price * qty, 2),
                    "product": "CNC",
                    "isin": h.get("isin", ""),
                    "exchanges": h.get("tradable_exchanges", ["NSE"])
                })
            if cleaned:
                self.last_known_holdings = cleaned
                self.session_expired = False
                self.last_auth_error = None
                return cleaned
            self.session_expired = False
            self.last_auth_error = None
            return self.last_known_holdings
        except Exception as e:
            err_l = str(e).lower()
            if any(k in err_l for k in ("401", "403", "expired", "unauthorized", "token")):
                self.session_expired = True
                self.access_token = None
                self.last_auth_error = "Groww session expired. Please reconnect your broker key."
            logger.warning(f"Failed to fetch live Groww holdings: {e}")
            return self.last_known_holdings

    def fetch_live_margins(self) -> Dict[str, Any]:
        """Fetches live available funds & cash balance from Groww account."""
        try:
            client = self.get_client()
            margins = client.get_available_margin_details()
            clear_cash = float(margins.get("clear_cash") or margins.get("equity_margin_details", {}).get("cnc_balance_available") or 0.0)
            self.last_known_cash = clear_cash
            return {
                "available_cash": clear_cash,
                "net_margin_used": float(margins.get("net_margin_used") or 0.0),
                "raw": margins
            }
        except Exception as e:
            err_l = str(e).lower()
            if any(k in err_l for k in ("401", "403", "expired", "unauthorized", "token")):
                self.session_expired = True
                self.access_token = None
                self.last_auth_error = "Groww session expired. Please reconnect your broker key."
            return {"available_cash": self.last_known_cash, "net_margin_used": 0.0}

    def fetch_live_positions(self) -> List[Dict[str, Any]]:
        """Fetches open intraday or F&O positions from Groww."""
        try:
            client = self.get_client()
            res = client.get_positions_for_user(timeout=5)
            positions = res.get("positions", []) if isinstance(res, dict) else []
            return positions
        except Exception as e:
            print("Failed to fetch Groww positions:", e)
            return []

    def place_live_order(self, order_data: Dict[str, Any]) -> Dict[str, Any]:
        """Places a live order via Groww."""
        client = self.get_client()
        sym = order_data["symbol"].upper()
        qty = int(order_data["quantity"])
        side = order_data["side"].upper()
        product = order_data.get("product", "CNC").upper()
        
        # Groww constants
        txn_type = GrowwAPI.TRANSACTION_TYPE_BUY if side == "BUY" else GrowwAPI.TRANSACTION_TYPE_SELL
        prod_type = GrowwAPI.PRODUCT_CNC if product == "CNC" else GrowwAPI.PRODUCT_MIS
        order_type = GrowwAPI.ORDER_TYPE_MARKET if order_data.get("order_type") == "MARKET" else GrowwAPI.ORDER_TYPE_LIMIT

        return client.place_order(
            trading_symbol=sym,
            quantity=qty,
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            transaction_type=txn_type,
            order_type=order_type,
            product=prod_type,
            price=float(order_data.get("price") or 0.0)
        )

# Global singleton
groww_adapter = GrowwTradeApiAdapter()

"""
pulse91/backend/engines/angel_adapter.py
Official Angel One SmartAPI Adapter
Uses the official smartapi-python SDK (v1.5.5) + pyotp
Documentation: https://smartapi.angelone.in/docs
"""

import logging
import threading
import time
from typing import Dict, Any, List, Optional, Tuple
import httpx
import pyotp

logger = logging.getLogger("pulse91.angel")

_SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"


class AngelAdapter:
    _scrip_cache: Dict[str, str] = {}
    _scrip_cache_ts: float = 0.0
    def __init__(
        self,
        api_key: Optional[str] = None,
        client_code: Optional[str] = None,
        pin: Optional[str] = None,
        totp_secret: Optional[str] = None
    ):
        self.api_key = api_key
        self.client_code = client_code
        self.pin = pin
        self.totp_secret = totp_secret
        self.client = None
        self.auth_token = None
        self.refresh_token = None
        self.feed_token = None
        self._session_at = 0.0
        self.session_expired = False
        self.last_auth_error = None
        self._holdings_cache: Optional[List[Dict[str, Any]]] = None
        self._holdings_at: float = 0.0
        self._funds_cache: Optional[Dict[str, Any]] = None
        self._funds_at: float = 0.0
        self._depth_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._depth_cache_max: int = 50
        self._rate_limit_until: float = 0.0
        self._lock = threading.Lock()
        self._data_lock = threading.Lock()

    def get_client(self, force_refresh: bool = False):
        if not self.api_key or not self.client_code or not self.pin:
            raise ValueError("Angel One API Key, Client Code, and PIN are required.")

        with self._lock:
            now = time.time()
            if not force_refresh and self.client is not None and self.auth_token and (now - self._session_at) < 21600:
                return self.client
            if now < self._rate_limit_until:
                wait_s = int(self._rate_limit_until - now) + 1
                raise ConnectionError(f"Angel One rate-limit cooldown active ({wait_s}s remaining). Please retry shortly.")

            try:
                from SmartApi import SmartConnect
                candidate = SmartConnect(api_key=self.api_key, timeout=4)

                # Generate 6-digit TOTP
                if self.totp_secret:
                    cleaned_totp = self.totp_secret.replace(" ", "").strip()
                    if len(cleaned_totp) == 6 and cleaned_totp.isdigit():
                        otp = cleaned_totp
                    else:
                        otp = pyotp.TOTP(cleaned_totp).now()
                else:
                    raise ValueError("TOTP Secret or current 6-digit TOTP is required for Angel One login.")

                data = candidate.generateSession(self.client_code, self.pin, otp)
                if data and data.get("status"):
                    self.auth_token = data.get("data", {}).get("jwtToken")
                    self.feed_token = data.get("data", {}).get("feedToken")
                    self.client = candidate
                    self._session_at = time.time()
                    self.session_expired = False
                    self.last_auth_error = None
                    return self.client
                else:
                    msg = data.get("message", "SmartAPI session generation failed.") if data else "No response"
                    self.session_expired = True
                    self.last_auth_error = msg
                    raise ConnectionError(f"Angel One Login Failed: {msg}")
            except Exception as e:
                err_l = str(e).lower()
                if "exceeding access rate" in err_l or "connection reset" in err_l or "connection aborted" in err_l or "timed out" in err_l:
                    self._rate_limit_until = time.time() + 120.0
                    logger.warning(f"Angel One login rate-limited/transient ({e}); cooling down 120s.")
                else:
                    logger.error(f"Failed to authenticate Angel One SmartAPI: {e}")
                raise

    def get_holdings(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        with self._data_lock:
            now = time.time()
            if not force_refresh and self._holdings_cache is not None and (now - self._holdings_at) < 60.0:
                return self._holdings_cache
            if now < self._rate_limit_until:
                return self._holdings_cache or []
            client = self.get_client()
            try:
                res = client.holding()
                if isinstance(res, dict) and res.get("status"):
                    data = res.get("data") or []
                    formatted = []
                    for h in data:
                        qty = int(h.get("totalqty", h.get("quantity", 0)))
                        avg_p = float(h.get("averageprice", h.get("avgPrice", 0.0)))
                        ltp = float(h.get("ltp", 0.0))
                        invested = round(qty * avg_p, 2)
                        cur_val = round(qty * ltp, 2)
                        pnl = round(cur_val - invested, 2)
                        pnl_pct = round((pnl / invested * 100) if invested > 0 else 0.0, 2)

                        raw_tsym = str(h.get("tradingsymbol") or "STOCK").strip().upper()
                        clean_sym = raw_tsym.rsplit("-", 1)[0] if raw_tsym.endswith(("-EQ", "-BE", "-BZ", "-SM", "-ST")) else raw_tsym
                        formatted.append({
                            "symbol": clean_sym,
                            "tradingsymbol": raw_tsym,
                            "company_name": clean_sym,
                            "quantity": qty,
                            "avg_buy_price": avg_p,
                            "ltp": ltp,
                            "invested_value": invested,
                            "current_value": cur_val,
                            "unrealized_pnl": pnl,
                            "pnl_pct": pnl_pct,
                            "product": h.get("producttype", "CNC"),
                            "date_bought": "LIVE",
                        })
                    self._holdings_cache = formatted
                    self._holdings_at = now
                    return formatted
                self._holdings_cache = []
                self._holdings_at = now
                return []
            except Exception as e:
                err_l = str(e).lower()
                if "exceeding access rate" in err_l or "connection reset" in err_l or "connection aborted" in err_l or "timed out" in err_l:
                    self._rate_limit_until = time.time() + 120.0
                    logger.warning(f"Angel One transient/rate error on get_holdings ({e}); cooling down 120s.")
                    return self._holdings_cache or []
                logger.error(f"Angel One get_holdings error: {e}")
                if self._holdings_cache is not None:
                    return self._holdings_cache
                raise

    def get_funds(self, force_refresh: bool = False) -> Dict[str, Any]:
        with self._data_lock:
            now = time.time()
            if not force_refresh and self._funds_cache is not None and (now - self._funds_at) < 60.0:
                return self._funds_cache
            if now < self._rate_limit_until:
                return self._funds_cache or {"available_cash": 0.0}
            if (now - self._holdings_at) < 0.35:
                time.sleep(0.35)
            client = self.get_client()
            try:
                res = client.rmsLimit()
                if isinstance(res, dict) and res.get("status"):
                    data = res.get("data") or {}
                    avail = float(data.get("net", data.get("availablecash", 0.0)))
                    out = {"available_cash": avail}
                    self._funds_cache = out
                    self._funds_at = time.time()
                    return out
                return self._funds_cache or {"available_cash": 0.0}
            except Exception as e:
                err_l = str(e).lower()
                if "exceeding access rate" in err_l or "connection reset" in err_l or "connection aborted" in err_l or "timed out" in err_l:
                    self._rate_limit_until = time.time() + 120.0
                    logger.warning(f"Angel One transient/rate error on get_funds ({e}); cooling down 120s.")
                    return self._funds_cache or {"available_cash": 0.0}
                logger.error(f"Angel One get_funds error: {e}")
                return self._funds_cache or {"available_cash": 0.0}

    def fetch_live_holdings(self) -> List[Dict[str, Any]]:
        return self.get_holdings()

    def _resolve_symbol_token(self, symbol: str) -> Tuple[str, str]:
        """Resolves NSE equity symbol (e.g. RELIANCE) to (RELIANCE-EQ, token) via 24h bounded cache."""
        clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        tsym = clean if clean.endswith("-EQ") else f"{clean}-EQ"

        now = time.time()
        if not AngelAdapter._scrip_cache or (now - AngelAdapter._scrip_cache_ts) > 86400:
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(_SCRIP_MASTER_URL)
                    resp.raise_for_status()
                    rows = resp.json()
                    if isinstance(rows, list):
                        eq_map = {}
                        for r in rows:
                            if r.get("exch_seg") == "NSE" and str(r.get("symbol", "")).endswith("-EQ"):
                                eq_map[str(r["symbol"]).upper()] = str(r["token"])
                        if eq_map:
                            AngelAdapter._scrip_cache = eq_map
                            AngelAdapter._scrip_cache_ts = now
            except Exception as e:
                logger.error(f"Angel One ScripMaster fetch failed: {e}")

        token = AngelAdapter._scrip_cache.get(tsym)
        if not token:
            raise ValueError(f"Angel One symbol token not found for {tsym} on NSE.")
        return tsym, token

    @staticmethod
    def _round_tick(price: float, tick: float = 0.05) -> float:
        """Rounds a price to the nearest valid NSE equity tick size (₹0.05)."""
        val = float(price or 0.0)
        if val <= 0:
            return 0.0
        return round(round(val / tick) * tick, 2)

    def place_live_order(self, order_data: Dict[str, Any]) -> Dict[str, Any]:
        """Places a live NSE equity order via Angel One SmartAPI."""
        client = self.get_client()
        tsym, token = self._resolve_symbol_token(str(order_data["symbol"]))
        side = str(order_data.get("side", "BUY")).upper()
        product_in = str(order_data.get("product", "CNC")).upper()
        product_type = "DELIVERY" if product_in == "CNC" else "INTRADAY"
        otype_in = str(order_data.get("order_type", "MARKET")).upper()
        is_amo = bool(order_data.get("is_amo", False))
        if otype_in == "SL":
            ordertype = "STOPLOSS_LIMIT"
            variety = "STOPLOSS"
        elif otype_in == "LIMIT":
            ordertype = "LIMIT"
            # Angel One SmartAPI deprecated variety='AMO' (returns AB1007);
            # after-hours orders must use variety='NORMAL'.
            variety = "NORMAL"
        else:
            ordertype = "MARKET"
            variety = "NORMAL"

        price = self._round_tick(float(order_data.get("price") or 0.0))
        trigger_price = self._round_tick(float(order_data.get("trigger_price") or 0.0))
        tag = str(order_data.get("tag") or "")[:20]

        orderparams = {
            "variety": variety,
            "tradingsymbol": tsym,
            "symboltoken": token,
            "transactiontype": side,
            "exchange": "NSE",
            "ordertype": ordertype,
            "producttype": product_type,
            "duration": "DAY",
            "price": str(round(price, 2)) if price > 0 else "0",
            "squareoff": "0",
            "stoploss": "0",
            "quantity": str(int(order_data["quantity"])),
        }
        if trigger_price > 0:
            orderparams["triggerprice"] = str(round(trigger_price, 2))
        if tag:
            orderparams["ordertag"] = tag
        if order_data.get("scrip_consent"):
            orderparams["scripconsent"] = "yes"

        res = client.placeOrderFullResponse(orderparams) if hasattr(client, "placeOrderFullResponse") else None
        if isinstance(res, dict):
            data = res.get("data") if isinstance(res.get("data"), dict) else {}
            if res.get("status") and data.get("orderid"):
                order_id = data["orderid"]
            else:
                msg = res.get("message") or res.get("error") or str(res)
                code = res.get("errorcode") or ""
                detail = f"Angel One rejected order ({code}): {msg}" if code else f"Angel One rejected order: {msg}"
                logger.error(f"{detail} | params={orderparams} | raw={res}")
                raise RuntimeError(detail)
        else:
            order_id = client.placeOrder(orderparams)
            if not order_id:
                raise RuntimeError("Angel One placeOrder returned empty order ID.")
        logger.info(f"Angel One order submitted: id={order_id} symbol={tsym} side={side} qty={orderparams['quantity']} type={ordertype} variety={variety} price={orderparams['price']}")
        return {"order_id": str(order_id), "broker": "Angel One", "status": "SUBMITTED"}

    def place_sl_order(self, order_data: Dict[str, Any]) -> Dict[str, Any]:
        """Places a broker-native STOPLOSS_LIMIT sell order on Angel One."""
        trig = self._round_tick(float(order_data.get("trigger_price") or order_data.get("price") or 0.0))
        limit_px = self._round_tick(trig * 0.995) if trig > 0 else 0.0
        return self.place_live_order({
            **order_data,
            "side": "SELL",
            "order_type": "SL",
            "trigger_price": trig,
            "price": limit_px,
        })

    def place_gtt_rule(
        self,
        symbol: str,
        quantity: int,
        trigger_price: float,
        limit_price: Optional[float] = None,
        side: str = "SELL",
        product: str = "CNC",
        timeperiod: int = 365,
    ) -> Dict[str, Any]:
        """Creates a single-leg multi-day broker-native GTT rule on Angel One SmartAPI."""
        client = self.get_client()
        tsym, token = self._resolve_symbol_token(symbol)
        trig = self._round_tick(float(trigger_price))
        side_u = side.upper()
        if limit_price is None:
            px = self._round_tick(trig * (0.995 if side_u == "SELL" else 1.005))
        else:
            px = self._round_tick(float(limit_price))
        qty = int(quantity)
        params = {
            "tradingsymbol": tsym,
            "symboltoken": token,
            "exchange": "NSE",
            "producttype": "DELIVERY" if product.upper() == "CNC" else "INTRADAY",
            "transactiontype": side_u,
            "price": px,
            "qty": qty,
            "disclosedqty": 0,
            "triggerprice": trig,
            "timeperiod": int(timeperiod),
        }
        rule_id = client.gttCreateRule(params)
        if not rule_id:
            raise RuntimeError(f"Angel One gttCreateRule returned empty rule id for {tsym}")
        logger.info(f"Angel One GTT rule created: id={rule_id} symbol={tsym} side={side_u} trigger={trig} price={px}")
        return {"gtt_id": str(rule_id), "broker": "Angel One", "type": "SINGLE", "status": "ACTIVE"}

    def place_gtt_oco(
        self,
        symbol: str,
        quantity: int,
        target_price: Optional[float],
        sl_price: Optional[float],
        product: str = "CNC",
        timeperiod: int = 365,
    ) -> Dict[str, Any]:
        """
        Places a broker-native GTT exit guard on Angel One:
        - Uses OCO (Target + SL together) when both prices are supplied.
        - Falls back to a single-leg SL GTT rule if OCO is unavailable or only SL is provided.
        """
        if target_price and sl_price:
            try:
                client = self.get_client()
                tsym, token = self._resolve_symbol_token(symbol)
                qty = int(quantity)
                t_trig = self._round_tick(float(target_price))
                s_trig = self._round_tick(float(sl_price))
                params = {
                    "tradingsymbol": tsym,
                    "symboltoken": token,
                    "exchange": "NSE",
                    "producttype": "DELIVERY" if product.upper() == "CNC" else "INTRADAY",
                    "transactiontype": "SELL",
                    "gttType": "OCO",
                    "price": self._round_tick(t_trig * 0.995),
                    "qty": qty,
                    "disclosedqty": 0,
                    "triggerprice": t_trig,
                    "stoplossprice": self._round_tick(s_trig * 0.995),
                    "stoplosstriggerprice": s_trig,
                    "timeperiod": int(timeperiod),
                }
                rule_id = client.gttCreateRule(params)
                if rule_id:
                    logger.info(f"Angel One GTT OCO created: id={rule_id} symbol={tsym} target={t_trig} sl={s_trig}")
                    return {"gtt_id": str(rule_id), "broker": "Angel One", "type": "OCO", "status": "ACTIVE"}
            except Exception as e:
                logger.warning(f"Angel One GTT OCO fallback to single SL GTT for {symbol}: {e}")
        if sl_price:
            return self.place_gtt_rule(symbol=symbol, quantity=quantity, trigger_price=sl_price, side="SELL", product=product, timeperiod=timeperiod)
        if target_price:
            return self.place_gtt_rule(symbol=symbol, quantity=quantity, trigger_price=target_price, side="SELL", product=product, timeperiod=timeperiod)
        raise ValueError("place_gtt_oco requires target_price or sl_price.")

    def cancel_gtt_rule(self, rule_id: str, symbol: str) -> Dict[str, Any]:
        client = self.get_client()
        tsym, token = self._resolve_symbol_token(symbol)
        res = client.gttCancelRule({"id": int(rule_id) if str(rule_id).isdigit() else rule_id, "symboltoken": token, "exchange": "NSE"})
        logger.info(f"Angel One GTT cancelled: id={rule_id} symbol={tsym}")
        return {"cancelled": True, "gtt_id": str(rule_id), "raw": res}

    def list_gtt_rules(self, status: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        client = self.get_client()
        res = client.gttLists(status or ["NEW", "ACTIVE"], 1, 50)
        if isinstance(res, dict) and res.get("status"):
            return res.get("data") or []
        return []

    def get_order_book(self) -> List[Dict[str, Any]]:
        client = self.get_client()
        try:
            res = client.orderBook()
            if isinstance(res, dict) and res.get("status"):
                return res.get("data") or []
        except Exception as e:
            logger.error(f"Angel One orderBook error: {e}")
        return []

    def get_market_depth(self, symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
        """Fetches live 5-level Bid/Ask market depth via Angel One SmartAPI getMarketData('FULL')."""
        from ..services.market_data import is_nse_market_open

        raw_sym = str(symbol or "").upper().replace(".NS", "").replace(".BO", "").strip()
        clean_sym = raw_sym.rsplit("-", 1)[0] if raw_sym.endswith(("-EQ", "-BE", "-BZ", "-SM", "-ST")) else raw_sym
        market_open = is_nse_market_open()
        ttl = 10.0 if market_open else 60.0

        with self._data_lock:
            now = time.time()
            cached_entry = self._depth_cache.get(clean_sym)
            if not force_refresh and cached_entry is not None:
                ts, payload = cached_entry
                if (now - ts) < ttl:
                    return {**payload, "is_market_open": market_open, "cached": True}

            if now < self._rate_limit_until:
                wait_s = int(self._rate_limit_until - now) + 1
                if cached_entry is not None:
                    return {
                        **cached_entry[1],
                        "is_market_open": market_open,
                        "cached": True,
                        "stale_reason": f"Angel One rate-limit cooldown active ({wait_s}s remaining).",
                    }
                return {
                    "available": False,
                    "broker": "AngelOne",
                    "symbol": clean_sym,
                    "is_market_open": market_open,
                    "reason": f"Angel One rate-limit cooldown active ({wait_s}s remaining). Please retry shortly.",
                }

            try:
                tsym, token = self._resolve_symbol_token(clean_sym)
                client = self.get_client()
                res = client.getMarketData("FULL", {"NSE": [token]})
            except Exception as e:
                err_l = str(e).lower()
                if any(k in err_l for k in ("exceeding access rate", "connection reset", "connection aborted", "timed out")):
                    self._rate_limit_until = time.time() + 120.0
                    logger.warning(f"Angel One transient/rate error on get_market_depth({clean_sym}): {e}; cooling down 120s.")
                else:
                    logger.warning(f"Angel One get_market_depth({clean_sym}) failed: {e}")
                if cached_entry is not None:
                    return {
                        **cached_entry[1],
                        "is_market_open": market_open,
                        "cached": True,
                        "stale_reason": str(e),
                    }
                return {
                    "available": False,
                    "broker": "AngelOne",
                    "symbol": clean_sym,
                    "is_market_open": market_open,
                    "reason": f"Unable to fetch Angel One depth: {e}",
                }

            if not isinstance(res, dict) or not res.get("status"):
                msg = res.get("message", "No market data returned.") if isinstance(res, dict) else "No response from Angel One."
                if "exceeding access rate" in str(msg).lower():
                    self._rate_limit_until = time.time() + 120.0
                return {
                    "available": False,
                    "broker": "AngelOne",
                    "symbol": clean_sym,
                    "is_market_open": market_open,
                    "reason": f"Angel One market data error: {msg}",
                }

            fetched = ((res.get("data") or {}).get("fetched")) or []
            if not fetched:
                return {
                    "available": False,
                    "broker": "AngelOne",
                    "symbol": clean_sym,
                    "tradingsymbol": tsym,
                    "is_market_open": market_open,
                    "reason": f"Angel One returned no market depth data for {tsym}.",
                }

            q = fetched[0] or {}
            depth = q.get("depth") if isinstance(q.get("depth"), dict) else {}

            def _parse_levels(raw_levels, reverse: bool):
                parsed = []
                for lvl in (raw_levels or [])[:5]:
                    if not isinstance(lvl, dict):
                        continue
                    price = float(lvl.get("price") or 0.0)
                    qty = int(lvl.get("quantity") or 0)
                    orders = int(lvl.get("orders") or 0)
                    if price > 0 or qty > 0:
                        parsed.append({"price": round(price, 2), "quantity": qty, "orders": orders})
                parsed.sort(key=lambda x: x["price"], reverse=reverse)
                return parsed[:5]

            bids = _parse_levels(depth.get("buy"), reverse=True)
            asks = _parse_levels(depth.get("sell"), reverse=False)

            payload: Dict[str, Any] = {
                "available": True,
                "broker": "AngelOne",
                "symbol": clean_sym,
                "tradingsymbol": str(q.get("tradingSymbol") or tsym),
                "is_market_open": market_open,
                "cached": False,
                "ltp": float(q.get("ltp") or 0.0),
                "open": float(q.get("open") or 0.0),
                "high": float(q.get("high") or 0.0),
                "low": float(q.get("low") or 0.0),
                "close": float(q.get("close") or 0.0),
                "avg_price": float(q.get("avgPrice") or 0.0),
                "trade_volume": int(q.get("tradeVolume") or 0),
                "net_change": float(q.get("netChange") or 0.0),
                "percent_change": float(q.get("percentChange") or 0.0),
                "upper_circuit": float(q.get("upperCircuit") or 0.0),
                "lower_circuit": float(q.get("lowerCircuit") or 0.0),
                "tot_buy_qty": int(q.get("totBuyQuan") or 0),
                "tot_sell_qty": int(q.get("totSellQuan") or 0),
                "feed_time": str(q.get("exchFeedTime") or ""),
                "trade_time": str(q.get("exchTradeTime") or ""),
                "bids": bids,
                "asks": asks,
            }

            if len(self._depth_cache) >= self._depth_cache_max and clean_sym not in self._depth_cache:
                oldest_key = min(self._depth_cache, key=lambda k: self._depth_cache[k][0])
                self._depth_cache.pop(oldest_key, None)
            self._depth_cache[clean_sym] = (time.time(), payload)
            return payload

angel_adapter = AngelAdapter()

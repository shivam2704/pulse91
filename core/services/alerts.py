"""
pulse91/core/services/alerts.py
Multi-Channel Trade Alert Dispatcher (Telegram Bot Live + WhatsApp Webhook).
"""

import os
import json
import hashlib
import ipaddress
import socket
import urllib.parse
import httpx
from typing import Dict, Any, List, Optional


def _validate_public_webhook_url(url: Optional[str]) -> Optional[str]:
    clean = (url or "").strip()
    if not clean:
        return None
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Webhook URL must use https:// with a valid hostname.")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        raise ValueError("Webhook URL cannot target local hosts.")

    def _reject_bad_ip(ip_obj) -> None:
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError("Webhook URL cannot target private or internal IP ranges.")

    try:
        ip = ipaddress.ip_address(host)
        _reject_bad_ip(ip)
    except ValueError as e:
        if "cannot target" in str(e):
            raise
        # Hostname (not literal IP): resolve DNS and verify every target IP is public
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror as ge:
            raise ValueError(f"Webhook hostname could not be resolved: {host}") from ge
        if not infos:
            raise ValueError(f"Webhook hostname resolved to no addresses: {host}")
        for info in infos:
            ip_str = info[4][0]
            _reject_bad_ip(ipaddress.ip_address(ip_str))
    return clean


class AlertService:
    def __init__(self):
        self.default_phone: Optional[str] = None
        self.telegram_chat_id: Optional[str] = None
        self._telegram_links: Dict[str, Dict[str, str]] = {}
        self._phone_configs: Dict[str, Dict[str, Optional[str]]] = {}
        self._account_logs: Dict[str, List[Dict[str, Any]]] = {}
        self.webhook_url = None
        self.alerts_log = []
        self._bot_username: Optional[str] = None

    def get_account_config(self, account_id: str) -> Dict[str, Optional[str]]:
        if account_id not in self._phone_configs:
            cfg: Dict[str, Optional[str]] = {"phone": None, "webhook": None}
            try:
                from .supabase_service import supabase_service
                raw = supabase_service.get_user_preference(account_id, "whatsapp")
                if isinstance(raw, dict):
                    cfg["phone"] = raw.get("phone")
                    cfg["webhook"] = raw.get("webhook")
            except Exception:
                pass
            self._phone_configs[account_id] = cfg
        return self._phone_configs[account_id]

    def get_account_logs_count(self, account_id: str) -> int:
        return len(self._account_logs.get(account_id, []))

    def set_config(self, phone: Optional[str] = None, webhook: Optional[str] = None, account_id: Optional[str] = None):
        safe_webhook = _validate_public_webhook_url(webhook) if webhook else None
        if account_id:
            cfg = self.get_account_config(account_id)
            if phone is not None:
                cfg["phone"] = (phone or "").strip() or None
            if webhook is not None:
                cfg["webhook"] = safe_webhook
            try:
                from .supabase_service import supabase_service
                supabase_service.set_user_preference(account_id, "whatsapp", cfg)
            except Exception:
                pass
        else:
            if phone is not None:
                self.default_phone = (phone or "").strip() or None
            if webhook is not None:
                self.webhook_url = safe_webhook

    def _get_telegram_token(self) -> str:
        return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()

    def get_link_code(self, account_id: str) -> str:
        """Deterministic short code per account_id for t.me/<bot>?start=<code> deep links."""
        return hashlib.sha256(f"pulse91:{account_id}".encode()).hexdigest()[:12]

    def get_telegram_link(self, account_id: Optional[str] = None) -> Optional[Dict[str, str]]:
        if account_id:
            if account_id in self._telegram_links:
                return self._telegram_links[account_id]
            try:
                from .supabase_service import supabase_service
                raw = supabase_service.get_user_preference(account_id, "telegram")
                if raw:
                    parsed = json.loads(raw) if isinstance(raw, str) else raw
                    if isinstance(parsed, dict) and parsed.get("chat_id"):
                        self._telegram_links[account_id] = parsed
                        return parsed
            except Exception:
                pass
            return None
        if self.telegram_chat_id:
            return {"chat_id": self.telegram_chat_id, "username": "Linked User"}
        return None

    def set_telegram_link(self, account_id: str, chat_id: str, username: str = "Telegram User"):
        info = {"chat_id": str(chat_id), "username": username}
        self._telegram_links[account_id] = info
        try:
            from .supabase_service import supabase_service
            supabase_service.set_user_preference(account_id, "telegram", info)
        except Exception:
            pass

    def unlink_telegram(self, account_id: str):
        self._telegram_links.pop(account_id, None)
        try:
            from .supabase_service import supabase_service
            supabase_service.set_user_preference(account_id, "telegram", None)
        except Exception:
            pass

    def set_telegram_chat_id(self, chat_id: Optional[str]):
        clean_id = (chat_id or "").strip() or None
        self.telegram_chat_id = clean_id
        try:
            from .supabase_service import supabase_service
            supabase_service.set_setting("telegram_chat_id", clean_id or "")
        except Exception:
            pass

    def get_telegram_bot_info(self) -> Dict[str, Any]:
        token = self._get_telegram_token()
        if not token:
            return {"configured": False, "username": None}
        if self._bot_username:
            return {"configured": True, "username": self._bot_username}
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.get(f"https://api.telegram.org/bot{token}/getMe")
                if res.status_code == 200:
                    data = res.json()
                    if data.get("ok"):
                        self._bot_username = data["result"].get("username")
                        return {"configured": True, "username": self._bot_username}
        except Exception:
            pass
        return {"configured": True, "username": self._bot_username}

    def detect_telegram_for_account(self, account_id: str) -> Dict[str, Any]:
        token = self._get_telegram_token()
        if not token:
            return {"success": False, "error": "TELEGRAM_BOT_TOKEN is not set in .env."}
        link_code = self.get_link_code(account_id)
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(f"https://api.telegram.org/bot{token}/getUpdates", params={"limit": 100})
                data = res.json()
                if not data.get("ok"):
                    return {"success": False, "error": data.get("description", "Telegram getUpdates failed.")}
                updates = data.get("result", [])
                # 1. Prefer exact deep-link match: /start <link_code>
                for upd in reversed(updates):
                    msg = upd.get("message") or upd.get("edited_message") or {}
                    text = (msg.get("text") or "").strip()
                    chat = msg.get("chat") or {}
                    if chat.get("id") and text == f"/start {link_code}":
                        uname = chat.get("username") or chat.get("first_name") or "Telegram User"
                        self.set_telegram_link(account_id, str(chat["id"]), uname)
                        return {"success": True, "linked": True, "chat_id": str(chat["id"]), "username": uname}

                return {
                    "success": False,
                    "linked": False,
                    "error": "Waiting for you to tap Start via the Pulse91 link in Telegram..."
                }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def detect_telegram_chat_id(self) -> Dict[str, Any]:
        return self.detect_telegram_for_account("DEFAULT")

    def send_telegram(self, message: str, chat_id: Optional[str] = None, account_id: Optional[str] = None) -> Dict[str, Any]:
        token = self._get_telegram_token()
        link = self.get_telegram_link(account_id) if not chat_id else None
        target_chat = (chat_id or (link.get("chat_id") if link else None) or ("" if account_id else self.telegram_chat_id) or "").strip()
        if not token:
            return {"success": False, "error": "TELEGRAM_BOT_TOKEN is not configured on server."}
        if not target_chat:
            return {"success": False, "error": "Telegram is not connected yet."}
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": target_chat, "text": message, "parse_mode": "Markdown"}
                )
                data = res.json()
                # Fallback to plain text if Markdown fails on special characters
                if not data.get("ok") and "parse" in str(data.get("description", "")).lower():
                    res = client.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json={"chat_id": target_chat, "text": message}
                    )
                    data = res.json()
                if data.get("ok"):
                    return {"success": True, "channel": "Telegram", "recipient": target_chat, "message_id": data["result"].get("message_id")}
                return {"success": False, "error": data.get("description", "Telegram sendMessage failed.")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def format_execution_alert(self, order_record: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> str:
        """
        Formats an instant notification for an executed BUY or SELL trade.
        """
        side = order_record.get("side", "BUY")
        sym = order_record.get("symbol")
        qty = order_record.get("quantity", 1)
        price = order_record.get("price", 0.0)
        mode = order_record.get("mode", "LIVE_DEMAT")
        ts = order_record.get("timestamp", "")
        total_val = round(price * qty, 2)

        is_buy = side.upper() == "BUY"
        icon = "🟢" if is_buy else "🔴"
        action_title = "BOUGHT (ENTRY)" if is_buy else "SOLD (EXIT / SQUARE-OFF)"

        msg = f"""⚡ *PULSE91 DEAL EXECUTED*
━━━━━━━━━━━━━━━━━━━━
{icon} *Action:* *{action_title}*
🎯 *Ticker:* *{sym}*
📦 *Quantity:* {qty} Shares
💰 *Exec Price:* ₹{price:,.2f}
💵 *Total Deal Value:* ₹{total_val:,.2f}
🏢 *Broker Gateway:* {mode}
⏰ *Executed At:* {ts} IST
"""
        if not is_buy and extra and "realized_pnl" in extra:
            pnl = extra["realized_pnl"]
            pnl_pct = extra.get("realized_pnl_pct", 0.0)
            pnl_label = "🟢 PROFIT BOOKED" if pnl >= 0 else "🔴 LOSS CUT"
            msg += f"""━━━━━━━━━━━━━━━━━━━━
📊 *Result:* {pnl_label}
💰 *Realized PnL:* ₹{pnl:+,.2f} ({pnl_pct:+.2f}%)
📌 *Exit Reason:* {extra.get('reason', 'Target 1 Hit / Market Square-off')}
"""
        elif is_buy and extra:
            t1 = extra.get("target_1")
            sl = extra.get("stop_loss")
            rr = extra.get("risk_reward", "1 : 2.0")
            t1_pct = round(((t1 - price) / price) * 100, 2) if (t1 and price) else 0.0
            sl_pct = round(((sl - price) / price) * 100, 2) if (sl and price) else 0.0
            msg += f"""━━━━━━━━━━━━━━━━━━━━
📈 *POSITION TARGETS:*
• *Target 1:* ₹{t1:,.2f} ({t1_pct:+.2f}%)
• *Stop-Loss:* ₹{sl:,.2f} ({sl_pct:+.2f}%)
• *Risk/Reward:* {rr}
"""

        msg += """━━━━━━━━━━━━━━━━━━━━
⚡ *Pulse91 Quant Terminal* • Dalal Street Execution"""
        return msg.strip()

    def format_trade_alert(self, evaluation: Dict[str, Any]) -> str:
        """
        Formats a clean, non-AI, professional Dalal Street WhatsApp trade alert.
        """
        sym = evaluation["symbol"]
        name = evaluation["company_name"]
        score = evaluation["confluence_score"]
        verdict = evaluation["verdict"]
        horizon = evaluation["horizon_name"]
        plan = evaluation["trade_plan"]
        ltp = evaluation["ltp"]
        p = evaluation["pillars"]

        p1_summary = p["pillar_1_market_regime"]["details"].get("nifty_trend", "Bullish")
        p2_summary = p["pillar_2_sector_momentum"]["details"].get("summary", "")
        p3_summary = p["pillar_3_technical_structure"]["details"].get("volume_surge", "")
        p4_summary = p["pillar_4_institutional_footprint"]["details"].get("delivery_percentage", "")

        msg = f"""📊 *PULSE91 DALAL STREET ALERT*
━━━━━━━━━━━━━━━━━━━━
🎯 *{sym}* — {name}
*LTP:* ₹{ltp:,.2f}
*Verdict:* *{verdict}* (Score: {score}/100)
*Time Horizon:* {horizon}

📈 *TRADE EXECUTION PLAN:*
• *Buy Zone:* {plan['entry_range']}
• *Stop-Loss:* ₹{plan['stop_loss_price']:,.2f} (-{plan['stop_loss_pct']}%)
• *Target 1:* ₹{plan['target_1_price']:,.2f} (+{plan['target_1_pct']}%)
• *Target 2:* ₹{plan['target_2_price']:,.2f} (+{plan['target_2_pct']}%)
• *Risk/Reward:* {plan['risk_reward_ratio']}

🔍 *5-PILLAR CONFLUENCE PROOFS:*
✅ *Market:* {p1_summary}
✅ *Sector RS:* {p2_summary}
✅ *Technicals:* Volume {p3_summary}
✅ *Delivery:* {p4_summary}
━━━━━━━━━━━━━━━━━━━━
⚡ *Pulse91 Terminal:* Execute in 1-Click via Demat"""
        return msg.strip()

    def dispatch_whatsapp(
        self,
        message: str,
        phone_number: Optional[str] = None,
        webhook_url: Optional[str] = None,
        account_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Sends the alert via Telegram Bot (when linked for account_id) and/or WhatsApp Webhook.
        """
        tg_result = None
        tg_link = self.get_telegram_link(account_id)
        if tg_link and self._get_telegram_token():
            tg_result = self.send_telegram(message, chat_id=tg_link.get("chat_id"), account_id=account_id)

        acct_cfg = self.get_account_config(account_id) if account_id else {}
        target_phone = phone_number or (acct_cfg.get("phone") if account_id else self.default_phone)
        if not target_phone:
            if tg_result and tg_result.get("success"):
                return {
                    "success": True,
                    "channel": "Telegram",
                    "recipient": tg_link.get("chat_id") if tg_link else None,
                    "message": "Telegram alert sent."
                }
            return {
                "success": True,
                "status": "SKIPPED_NO_PHONE",
                "channel": "WhatsApp",
                "recipient": None,
                "message": "Notification skipped: No WhatsApp phone or Telegram Chat ID configured (optional)."
            }

        target_webhook = _validate_public_webhook_url(webhook_url) if webhook_url else (acct_cfg.get("webhook") if account_id else self.webhook_url)

        log_entry = {
            "recipient": target_phone,
            "message": message,
            "channel": "WhatsApp"
        }
        acct_logs = self._account_logs.setdefault(account_id or "DEFAULT", [])
        acct_logs.insert(0, log_entry)
        if len(acct_logs) > 100:
            del acct_logs[100:]

        if target_webhook:
            try:
                with httpx.Client(timeout=3.0, follow_redirects=False) as client:
                    res = client.post(target_webhook, json={"to": target_phone, "message": message})
                    return {"success": res.status_code in [200, 201], "status": res.status_code, "telegram": tg_result}
            except Exception as e:
                return {"success": False, "error": str(e), "telegram": tg_result}

        return {
            "success": True,
            "channel": "Telegram" if (tg_result and tg_result.get("success")) else "WhatsApp",
            "recipient": target_phone,
            "preview": message,
            "telegram": tg_result,
            "message": f"Alert dispatched to {target_phone}."
        }

# Global singleton (keep WhatsAppAlerter / whatsapp_alerter aliases for backward compatibility)
alert_service = AlertService()
WhatsAppAlerter = AlertService
whatsapp_alerter = alert_service

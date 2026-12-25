"""
pulse91/backend/routers/alerts_router.py
API endpoints for WhatsApp and Webhook Trade Alerts
"""

from fastapi import APIRouter, HTTPException, Depends
from typing import Optional
from ..services import whatsapp_alerter
from ..services.auth_service import get_current_user_id
from ..quant import confluence_engine
from ..models import WhatsAppSendPayload, WhatsAppConfigPayload, TelegramConfigPayload

router = APIRouter(prefix="/api/v1/alerts", tags=["WhatsApp & Webhook Alerts"])

@router.get("/config")
def get_whatsapp_config(account_id: str = Depends(get_current_user_id)):
    """
    Returns current active Telegram & WhatsApp alert configuration for the user.
    """
    bot_info = whatsapp_alerter.get_telegram_bot_info()
    bot_user = bot_info.get("username")
    link_code = whatsapp_alerter.get_link_code(account_id)
    tg_link = whatsapp_alerter.get_telegram_link(account_id)
    deep_link = f"https://t.me/{bot_user}?start={link_code}" if bot_user else None

    acct_cfg = whatsapp_alerter.get_account_config(account_id)
    return {
        "success": True,
        "phone_number": acct_cfg.get("phone"),
        "webhook_url": acct_cfg.get("webhook"),
        "is_linked": bool(acct_cfg.get("phone")),
        "is_telegram_linked": bool(tg_link),
        "telegram_username": tg_link.get("username") if tg_link else None,
        "telegram_bot_configured": bot_info.get("configured", False),
        "telegram_bot_username": bot_user,
        "telegram_deep_link": deep_link,
        "recent_alerts_count": whatsapp_alerter.get_account_logs_count(account_id)
    }

@router.post("/telegram/config")
def update_telegram_config(
    payload: TelegramConfigPayload,
    account_id: str = Depends(get_current_user_id)
):
    """
    Unlinks Telegram for the authenticated user.
    Linking requires cryptographic /start <code> deep-link verification via /telegram/detect.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to manage Telegram alerts.")
    clean_id = (payload.chat_id or "").strip()
    if clean_id:
        raise HTTPException(
            status_code=400,
            detail="Direct chat_id linking is disabled for security. Use the Telegram deep-link (/telegram/detect)."
        )
    whatsapp_alerter.unlink_telegram(account_id)
    return {
        "success": True,
        "is_telegram_linked": False,
        "message": "Telegram alerts unlinked."
    }

@router.post("/telegram/detect")
def detect_telegram_chat(account_id: str = Depends(get_current_user_id)):
    """
    Detects and links the user's Telegram account after they tap Start on the bot deep link.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to link Telegram alerts.")
    return whatsapp_alerter.detect_telegram_for_account(account_id)

@router.post("/telegram/disconnect")
def disconnect_telegram(account_id: str = Depends(get_current_user_id)):
    """
    Unlinks the user's Telegram account.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to manage Telegram alerts.")
    whatsapp_alerter.unlink_telegram(account_id)
    return {"success": True, "is_telegram_linked": False, "message": "Telegram disconnected."}

@router.post("/telegram/test")
def send_test_telegram_alert(
    payload: Optional[TelegramConfigPayload] = None,
    account_id: str = Depends(get_current_user_id)
):
    """
    Sends a real test institutional trade alert strictly to the authenticated user's linked Telegram.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to send Telegram alerts.")
    tg_link = whatsapp_alerter.get_telegram_link(account_id)
    target_chat = tg_link.get("chat_id") if tg_link else None
    if not target_chat:
        raise HTTPException(status_code=400, detail="Telegram is not linked to your account yet.")
    test_msg = """⚡ *PULSE91 QUANT TERMINAL • TEST VERIFIED*
━━━━━━━━━━━━━━━━━━━━
🟢 *Status:* *Telegram Alerts Connected*
📈 *Automated Alerts Enabled:*
• Instant Deal Fill Receipts (Buy & Sell)
• Dynamic ATR Target 1 & Stop-Loss Triggers
• Monday 08:00 AM Top-15 VCP Picks"""
    res = whatsapp_alerter.send_telegram(test_msg, chat_id=target_chat, account_id=account_id)
    return {
        **res,
        "preview": test_msg
    }

@router.post("/config")
def update_whatsapp_config(
    payload: WhatsAppConfigPayload,
    account_id: str = Depends(get_current_user_id),
):
    """
    Updates the linked WhatsApp phone number and alert preferences for this account.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to save alert preferences.")
    try:
        clean_phone = payload.phone_number.strip() if payload.phone_number else ""
        if clean_phone:
            if not clean_phone.startswith('+'):
                clean_phone = f"+91{clean_phone}" if len(clean_phone) == 10 else f"+{clean_phone}"
            whatsapp_alerter.set_config(phone=clean_phone, webhook=payload.webhook_url, account_id=account_id)
            return {
                "success": True,
                "message": f"WhatsApp successfully linked to {clean_phone}",
                "phone_number": clean_phone,
                "is_linked": True
            }
        else:
            whatsapp_alerter.set_config(phone="", webhook=payload.webhook_url, account_id=account_id)
            return {
                "success": True,
                "message": "WhatsApp notifications disabled (No phone configured)",
                "phone_number": None,
                "is_linked": False
            }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/test")
def send_test_whatsapp_alert(
    payload: Optional[WhatsAppConfigPayload] = None,
    account_id: str = Depends(get_current_user_id),
):
    """
    Sends a test institutional trade alert receipt to verify WhatsApp connectivity.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to dispatch test alerts.")
    try:
        acct_cfg = whatsapp_alerter.get_account_config(account_id)
        target_phone = payload.phone_number if payload and payload.phone_number else acct_cfg.get("phone")
        test_msg = f"""⚡ *PULSE91 DEMAT GATEWAY • TEST VERIFIED*
━━━━━━━━━━━━━━━━━━━━
🟢 *Status:* *WhatsApp Gateway Linked Successfully*
📱 *Target Phone:* {target_phone}
⏰ *Timestamp:* Live Dalal Street Feed
🛡️ *SEBI Compliance:* Hardware Fault-Safe GTT Active

📈 *AUTOMATED NOTIFICATIONS ENABLED:*
• Instant Deal Fill Receipts (CNC & MIS)
• Dynamic ATR Target 1 Profit Exits
• Volatility Trailing Stop-Loss Protection Triggers
• Monday 09:15 AM Top-15 VCP Momentum Picks
━━━━━━━━━━━━━━━━━━━━
⚡ *Pulse91 Quant Terminal* • Dalal Street Engine"""
        res = whatsapp_alerter.dispatch_whatsapp(
            test_msg,
            target_phone,
            payload.webhook_url if payload else None,
            account_id=account_id,
        )
        return {
            "success": True,
            "recipient": target_phone,
            "preview": test_msg,
            "dispatch_result": res
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/whatsapp/format")
def format_whatsapp_alert(symbol: str, account_id: str = Depends(get_current_user_id)):
    """
    Generates cleanly formatted WhatsApp alert text for a given stock.
    """
    try:
        evaluation = confluence_engine.evaluate_stock(symbol)
        text = whatsapp_alerter.format_trade_alert(evaluation)
        return {
            "success": True,
            "symbol": symbol.upper(),
            "formatted_message": text
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/whatsapp/send")
def send_whatsapp_alert(
    payload: WhatsAppSendPayload,
    account_id: str = Depends(get_current_user_id),
):
    """
    Dispatches a live WhatsApp trade alert for a given stock.
    """
    if account_id.startswith("GUEST_"):
        raise HTTPException(status_code=401, detail="Sign in required to dispatch WhatsApp alerts.")
    try:
        evaluation = confluence_engine.evaluate_stock(payload.symbol)
        text = whatsapp_alerter.format_trade_alert(evaluation)
        res = whatsapp_alerter.dispatch_whatsapp(text, payload.phone_number, payload.webhook_url, account_id=account_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

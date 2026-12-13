"""
Backward-compatibility shim for pulse91.core.engines.whatsapp_alerter.
All alert logic (Telegram + WhatsApp) is maintained in pulse91.core.services.alerts.
"""
from ..services.alerts import *

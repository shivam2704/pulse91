"""
pulse91/core/services/crypto_service.py
Symmetric Fernet (AES-128-CBC + HMAC-SHA256) encryption for per-user broker credentials.
"""

import os
import json
import base64
import hashlib
import logging
from typing import Any, Dict, Optional
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger("crypto_service")


def _get_fernet() -> Fernet:
    raw_key = (os.getenv("BROKER_ENCRYPTION_KEY") or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode())
        except Exception:
            derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode()).digest())
            return Fernet(derived)

    if os.getenv("ENV", "").lower() == "production":
        raise RuntimeError("BROKER_ENCRYPTION_KEY must be set in production.")

    logger.warning("BROKER_ENCRYPTION_KEY not set — using local dev-only Fernet key.")
    derived = base64.urlsafe_b64encode(hashlib.sha256(b"pulse91-local-dev-fernet-seed").digest())
    return Fernet(derived)


def encrypt_broker_credentials(payload: Dict[str, Any]) -> str:
    """Encrypts a broker credentials dict into a URL-safe Fernet token."""
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def decrypt_broker_credentials(token: str) -> Optional[Dict[str, Any]]:
    """Decrypts a Fernet token back into a credentials dict, or None if invalid."""
    if not token:
        return None
    try:
        raw = _get_fernet().decrypt(token.encode("utf-8"))
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except (InvalidToken, Exception):
        return None

"""
pulse91/core/services/crypto_service.py
Symmetric Fernet (AES-128-CBC + HMAC-SHA256) encryption for per-user broker credentials.
"""

import os
import json
import base64
import hashlib
from typing import Any, Dict, Optional
from cryptography.fernet import Fernet, InvalidToken


def _get_fernet() -> Fernet:
    raw_key = (os.getenv("BROKER_ENCRYPTION_KEY") or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode())
        except Exception:
            derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode()).digest())
            return Fernet(derived)

    # Fallback: derive a deterministic 32-byte key from server secret if BROKER_ENCRYPTION_KEY is unset
    seed = (os.getenv("SUPABASE_KEY") or "pulse91-local-dev-fernet-seed").strip()
    derived = base64.urlsafe_b64encode(hashlib.sha256(f"pulse91-broker:{seed}".encode()).digest())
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

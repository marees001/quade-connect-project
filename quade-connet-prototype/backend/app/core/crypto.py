"""Symmetric encryption helpers for stored OAuth tokens and provider secrets."""

import base64
import hashlib
import os
from cryptography.fernet import Fernet, InvalidToken
from app.core.config import settings


def _derive_fernet_key() -> bytes:
    """Resolve Fernet key from TOKEN_ENCRYPTION_KEY or derive deterministically from SECRET_KEY."""
    configured = (os.getenv("TOKEN_ENCRYPTION_KEY") or settings.TOKEN_ENCRYPTION_KEY or "").strip()
    if configured:
        raw = configured.encode("utf-8")
        # Validate that configured key is a valid urlsafe base64 32-byte Fernet key
        try:
            Fernet(raw)
            return raw
        except Exception as exc:
            raise ValueError(
                "TOKEN_ENCRYPTION_KEY must be a valid 32-byte urlsafe base64 Fernet key."
            ) from exc

    secret = os.getenv("SECRET_KEY") or settings.SECRET_KEY
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_fernet() -> Fernet:
    return Fernet(_derive_fernet_key())


def generate_encryption_key() -> str:
    """Generate a fresh urlsafe base64-encoded 32-byte Fernet key."""
    return Fernet.generate_key().decode("utf-8")


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a plaintext secret string into a UTF-8 Fernet token."""
    if plaintext is None:
        raise ValueError("Cannot encrypt None secret.")
    if plaintext == "":
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a stored Fernet ciphertext back into plaintext."""
    if ciphertext is None:
        raise ValueError("Cannot decrypt None ciphertext.")
    if ciphertext == "":
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt secret; check TOKEN_ENCRYPTION_KEY or SECRET_KEY.") from exc

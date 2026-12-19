"""Encryption of provider API keys at rest (AES-256-GCM).

APP_ENCRYPTION_KEY is the current master key; APP_ENCRYPTION_KEY_ID names it;
APP_ENCRYPTION_PREVIOUS_KEYS holds "id:key,id:key" entries so keys encrypted
with an older key can still be decrypted until they are rotated.
"""
from __future__ import annotations

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import Settings


class KeyEncryptionError(Exception):
    """Raised when a stored key cannot be encrypted or decrypted."""


class EncryptionNotConfigured(KeyEncryptionError):
    pass


def _derive(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encryption_configured(settings: Settings) -> bool:
    return bool(settings.app_encryption_key.get_secret_value().strip())


def _keyring(settings: Settings) -> dict[str, bytes]:
    ring: dict[str, bytes] = {}
    for entry in settings.app_encryption_previous_keys.split(","):
        entry = entry.strip()
        if not entry:
            continue
        key_id, sep, secret = entry.partition(":")
        if sep and key_id.strip() and secret.strip():
            ring[key_id.strip()] = _derive(secret.strip())
    current = settings.app_encryption_key.get_secret_value().strip()
    if current:
        ring[settings.app_encryption_key_id.strip() or "v1"] = _derive(current)
    return ring


def encrypt_api_key(plaintext: str, settings: Settings) -> tuple[str, str]:
    """Return (ciphertext, key_id). Ciphertext is base64(nonce + AES-GCM output)."""
    if not encryption_configured(settings):
        raise EncryptionNotConfigured("API key encryption is not configured on this server.")
    key_id = settings.app_encryption_key_id.strip() or "v1"
    aes = AESGCM(_derive(settings.app_encryption_key.get_secret_value().strip()))
    nonce = os.urandom(12)
    sealed = aes.encrypt(nonce, plaintext.encode("utf-8"), key_id.encode("utf-8"))
    return base64.urlsafe_b64encode(nonce + sealed).decode("ascii"), key_id


def decrypt_api_key(ciphertext: str, key_id: str | None, settings: Settings) -> str:
    ring = _keyring(settings)
    key = ring.get(key_id or "")
    if key is None:
        raise KeyEncryptionError("The stored API key was encrypted with an unknown key id.")
    try:
        raw = base64.urlsafe_b64decode(ciphertext.encode("ascii"))
        nonce, sealed = raw[:12], raw[12:]
        plaintext = AESGCM(key).decrypt(nonce, sealed, (key_id or "").encode("utf-8"))
    except (InvalidTag, ValueError, TypeError) as exc:
        raise KeyEncryptionError("The stored API key could not be decrypted.") from exc
    return plaintext.decode("utf-8")


def key_last4(api_key: str) -> str:
    return api_key[-4:] if len(api_key) >= 4 else ""

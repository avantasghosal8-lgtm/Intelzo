"""Fernet-based encryption for connector credentials at rest (Phase 3.4,
document/Phases/phase-3.4-connectors-and-actions.md §2). A high-entropy
random token (Fernet key), not a user password, so a fast symmetric cipher
is the right tool — no KDF needed."""

from __future__ import annotations

from cryptography.fernet import Fernet

from .settings import settings


def encrypt_credentials(plaintext: str) -> bytes:
    if not settings.credentials_encryption_key:
        raise RuntimeError("credentials_encryption_key is not configured")
    return Fernet(settings.credentials_encryption_key.encode()).encrypt(plaintext.encode())


def decrypt_credentials(ciphertext: bytes) -> str:
    if not settings.credentials_encryption_key:
        raise RuntimeError("credentials_encryption_key is not configured")
    return Fernet(settings.credentials_encryption_key.encode()).decrypt(ciphertext).decode()

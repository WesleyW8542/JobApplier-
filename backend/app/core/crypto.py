"""Authenticated encryption for secrets stored in the database.

AES-256-GCM from ``cryptography`` (no custom crypto). Every ciphertext is bound to its
owner and purpose through associated data, so a ciphertext copied into another user's row
(or another column) fails to decrypt. The key lives outside the database (env var or a key
file). M10 upgrades this to per-user data keys wrapped by a key-encryption key (D8); the
``key_id`` stored next to each ciphertext makes that migration possible.
"""

import base64
import hmac
import logging
import os
import secrets
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Environment, Settings

logger = logging.getLogger(__name__)

KEY_ID = "app-v1"
_NONCE_BYTES = 12


class SecretsKeyError(RuntimeError):
    pass


class DecryptionError(Exception):
    """Wrong key, wrong owner or tampered data. Never includes the data itself."""


def _decode_key(raw: str) -> bytes:
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except ValueError as exc:
        raise SecretsKeyError("SECRETS_KEY must be base64.") from exc
    if len(key) != 32:
        raise SecretsKeyError("SECRETS_KEY must decode to 32 bytes.")
    return key


def _load_or_create_key_file(path: Path) -> bytes:
    if path.exists():
        return _decode_key(path.read_text(encoding="ascii"))
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    # O_EXCL: never overwrite a key created concurrently; losing a key loses every secret.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(encoded)
    logger.warning("created development secrets key file at %s (back it up)", path)
    return _decode_key(encoded)


def load_key(settings: Settings) -> bytes:
    if settings.secrets_key is not None:
        return _decode_key(settings.secrets_key.get_secret_value())
    if settings.environment is Environment.PRODUCTION:
        raise SecretsKeyError("SECRETS_KEY must be set in production.")
    return _load_or_create_key_file(settings.secrets_key_file)


class SecretBox:
    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)
        self.key_id = KEY_ID
        self._index_key = hmac.digest(key, b"jobapplier:vault-index:v1", "sha256")

    @staticmethod
    def _aad(user_id: uuid.UUID, purpose: str) -> bytes:
        return f"{user_id}:{purpose}".encode()

    def fingerprint(self, value: str, *, purpose: str) -> str:
        return hmac.digest(self._index_key, f"{purpose}:{value}".encode(), "sha256").hex()

    def encrypt(self, plaintext: str, *, user_id: uuid.UUID, purpose: str) -> bytes:
        nonce = secrets.token_bytes(_NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, plaintext.encode(), self._aad(user_id, purpose))

    def decrypt(self, blob: bytes, *, user_id: uuid.UUID, purpose: str) -> str:
        try:
            nonce, body = blob[:_NONCE_BYTES], blob[_NONCE_BYTES:]
            return self._aead.decrypt(nonce, body, self._aad(user_id, purpose)).decode()
        except (InvalidTag, ValueError) as exc:
            raise DecryptionError("Stored secret could not be decrypted.") from exc

"""Passphrase-encrypted credential backups.

Standard construction from the ``cryptography`` library, no custom primitives: scrypt derives
a 256-bit key from the passphrase and a random salt, and AES-256-GCM encrypts the payload.
The header (format, version, KDF parameters, nonce) is authenticated as associated data, so a
tampered header fails decryption like tampered ciphertext does. KDF parameters read from a
file are bounded so a crafted backup can't demand unbounded memory or CPU.
"""

import base64
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

FORMAT = "jobapplier-credential-backup"
VERSION = 1
# OWASP's scrypt baseline: N=2^17, r=8, p=1 (about 128 MiB, well under a second).
DEFAULT_N, R, P = 2**17, 8, 1
MIN_N, MAX_N = 2**15, 2**20
MIN_PASSPHRASE = 12


class BackupError(Exception):
    """Message is safe to show to the user."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: object) -> bytes:
    if not isinstance(value, str):
        raise BackupError("This backup file is damaged.")
    try:
        return base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise BackupError("This backup file is damaged.") from exc


def _derive(passphrase: str, salt: bytes, n: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=R, p=P).derive(passphrase.encode("utf-8"))


def _aad(header: dict[str, Any]) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode()


def seal(payload: dict[str, Any], passphrase: str, *, n: int = DEFAULT_N) -> bytes:
    if len(passphrase) < MIN_PASSPHRASE:
        raise BackupError(f"Use a backup passphrase of at least {MIN_PASSPHRASE} characters.")
    salt, nonce = os.urandom(16), os.urandom(12)
    header = {
        "format": FORMAT,
        "version": VERSION,
        "kdf": {"name": "scrypt", "n": n, "r": R, "p": P, "salt": _b64(salt)},
        "cipher": "AES-256-GCM",
        "nonce": _b64(nonce),
    }
    key = _derive(passphrase, salt, n)
    ciphertext = AESGCM(key).encrypt(nonce, json.dumps(payload).encode(), _aad(header))
    return json.dumps({**header, "ciphertext": _b64(ciphertext)}, indent=2).encode()


def is_backup(document: object) -> bool:
    return isinstance(document, dict) and document.get("format") == FORMAT


def open_backup(document: dict[str, Any], passphrase: str) -> dict[str, Any]:
    if document.get("version") != VERSION or document.get("cipher") != "AES-256-GCM":
        raise BackupError("This backup was made by an unsupported version.")
    kdf = document.get("kdf")
    if not isinstance(kdf, dict) or kdf.get("name") != "scrypt":
        raise BackupError("This backup file is damaged.")
    n = kdf.get("n")
    if not isinstance(n, int) or not (MIN_N <= n <= MAX_N) or n & (n - 1):
        raise BackupError("This backup uses unsupported encryption settings.")
    if kdf.get("r") != R or kdf.get("p") != P:
        raise BackupError("This backup uses unsupported encryption settings.")
    header = {k: document[k] for k in ("format", "version", "kdf", "cipher", "nonce")}
    salt, nonce = _unb64(kdf.get("salt")), _unb64(document.get("nonce"))
    ciphertext = _unb64(document.get("ciphertext"))
    if len(salt) != 16 or len(nonce) != 12:
        raise BackupError("This backup file is damaged.")
    try:
        plaintext = AESGCM(_derive(passphrase, salt, n)).decrypt(nonce, ciphertext, _aad(header))
    except InvalidTag as exc:
        raise BackupError("Wrong passphrase, or the backup file was changed.") from exc
    try:
        payload = json.loads(plaintext)
    except ValueError as exc:
        raise BackupError("This backup file is damaged.") from exc
    if not isinstance(payload, dict):
        raise BackupError("This backup file is damaged.")
    return payload

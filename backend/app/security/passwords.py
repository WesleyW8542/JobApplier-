"""Hashing for passwords of *our own* app accounts (argon2id, one-way).

Third-party career-portal passwords are a different problem (they must be
recoverable) and live in the encrypted credential vault (Milestone 10).
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# argon2-cffi defaults follow RFC 9106's recommended low-memory profile.
_hasher = PasswordHasher()

# Verified against when the email doesn't exist, so response time doesn't reveal
# which emails are registered.
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)

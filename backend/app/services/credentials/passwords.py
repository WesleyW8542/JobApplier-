"""Generate passwords with the OS cryptographic random source."""

import secrets
import string


def generate_password(length: int, symbols: str) -> str:
    groups = [string.ascii_uppercase, string.ascii_lowercase, string.digits]
    if symbols:
        groups.append(symbols)
    alphabet = "".join(groups)
    # Rejection sampling keeps all valid strings equally likely.
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(char in group for char in candidate) for group in groups):
            return candidate

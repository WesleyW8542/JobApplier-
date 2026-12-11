"""Per-IP rate limits for unauthenticated endpoints (login, registration).

Fixed windows held in process memory: right for the single-process local deployment this
project targets. A multi-process or hosted deployment needs a shared store (Postgres or
Redis), see docs/DEPLOYMENT.md. Account lockout (per email) stays in place alongside this.
"""

import threading
import time
from dataclasses import dataclass

from starlette.requests import Request

TRUSTED_PROXIES = {"127.0.0.1", "::1"}  # the Next.js server forwarding /api requests


@dataclass(frozen=True)
class Limit:
    name: str
    requests: int
    window_seconds: int


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], tuple[float, int]] = {}

    def hit(self, limit: Limit, key: str) -> int | None:
        """Count a request. Returns seconds to wait when over the limit, else None."""
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 50_000:  # bound memory under abuse
                self._hits = {k: v for k, v in self._hits.items() if v[0] > now}
            reset, count = self._hits.get((limit.name, key), (0.0, 0))
            if reset <= now:
                reset, count = now + limit.window_seconds, 0
            count += 1
            self._hits[(limit.name, key)] = (reset, count)
            if count > limit.requests:
                return max(1, int(reset - now))
            return None


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is only believed from the local proxy, and
    only its last hop (the one our proxy added) is used."""
    peer = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if peer in TRUSTED_PROXIES and forwarded:
        last = forwarded.split(",")[-1].strip()
        if last and len(last) <= 64:
            return last
    return peer

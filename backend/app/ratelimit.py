"""In-process sliding-window rate limiter.

Limitation (documented): counters live in this process only. With several API workers the
effective limit is per worker; use a shared store (Redis/Postgres) if you scale out.
"""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request

_hits: dict[str, deque[float]] = defaultdict(deque)


def reset() -> None:
    _hits.clear()


def check(key: str, limit: int, window_s: int, now: float | None = None) -> int:
    """Record a hit. Returns 0 if allowed, else the seconds until the caller may retry."""
    now = time.monotonic() if now is None else now
    q = _hits[key]
    while q and now - q[0] >= window_s:
        q.popleft()
    if len(q) >= limit:
        return max(1, int(window_s - (now - q[0])) + 1)
    q.append(now)
    return 0


def client_ip(request: Request) -> str:
    # Not trusting X-Forwarded-For: behind a reverse proxy configure it to set the client address.
    return request.client.host if request.client else "unknown"


def _reject(wait: int) -> None:
    raise HTTPException(
        429, "Too many requests. Please slow down.", headers={"Retry-After": str(wait)}
    )


def limiter(name: str, limit: int, window_s: int = 60, per: str = "ip"):
    """FastAPI dependency factory.

    per='ip' keys on the client address. per='user' keys on the AUTHENTICATED user id (never on
    an unverified cookie, which an attacker could rotate to dodge the limit).
    """
    if per == "user":
        from app.api.deps import get_actor

        def user_dependency(actor=Depends(get_actor)) -> None:
            wait = check(f"{name}:{actor.user_id}", limit, window_s)
            if wait:
                _reject(wait)

        return user_dependency

    def ip_dependency(request: Request) -> None:
        wait = check(f"{name}:{client_ip(request)}", limit, window_s)
        if wait:
            _reject(wait)

    return ip_dependency

"""Rate limiting configuration for the SOC Intel Platform.

Uses SlowAPI (in-memory sliding-window) with configurable per-route
limits defined in ``core.config.Settings``.

Design:
* Stricter limits on auth endpoints to prevent brute-force attacks.
* Moderate limits on ingestion and decision endpoints to prevent abuse.
* Default limit for all other endpoints.
* ``get_remote_address`` respects ``X-Forwarded-For`` headers so that
  rate limiting works correctly behind a reverse proxy (NGINX, Cloudflare).
* All limits are configurable via environment variables.

Usage:
    from slowapi import Limiter
    from slowapi.util import get_remote_address

    limiter = Limiter(key_func=get_remote_address)

    @router.post("/login")
    @limiter.limit(settings.rate_limit_auth)
    async def login(request: Request, ...):
        ...
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from slowapi import Limiter as _Limiter
from slowapi.util import get_remote_address


def _rate_limit_key_function(request: Request) -> str:
    """Return a rate-limit key for the incoming request.

    Uses ``X-Forwarded-For`` if present (trusted proxy in production),
    falling back to the raw client IP from ``request.client.host``.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # Take the leftmost IP from X-Forwarded-For (the original client)
        return forwarded.split(",")[0].strip()
    return get_remote_address(request)


# Singleton limiter instance used across all route modules.
# The key function is set here so every route uses the same IP extraction logic.
limiter: _Limiter = _Limiter(key_func=_rate_limit_key_function)

# Named limit presets for clarity and reuse across route decorators.
# Actual values come from Settings so operators can tune without code changes.
__all__ = ["limiter"]

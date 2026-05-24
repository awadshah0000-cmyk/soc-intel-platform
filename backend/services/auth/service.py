"""Auth service — password hashing, JWT creation, token validation.

Uses passlib (bcrypt) for password hashing and python-jose for JWT.
All operations are pure functions — no DB access in this module.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from core.config import settings

# ── Password hashing ───────────────────────────────────────────────────

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return _pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    return _pwd_context.verify(plain, hashed)


# ── JWT creation & validation ─────────────────────────────────────────


def create_access_token(
    subject: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token.

    Returns (token_string, expiry_seconds).
    """
    expiry = expires_delta or timedelta(minutes=settings.jwt_expiry_minutes)
    now = datetime.now(timezone.utc)
    expire = now + expiry

    claims = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": expire,
    }
    token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, int(expiry.total_seconds())


def decode_access_token(token: str) -> dict | None:
    """Decode and validate a JWT access token.

    Returns the claims dict on success, or ``None`` if the token is
    expired, malformed, or otherwise invalid.
    """
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        return claims
    except JWTError:
        return None

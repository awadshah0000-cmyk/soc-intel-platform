"""FastAPI dependencies for JWT authentication and RBAC.

Usage in routes::

    from services.auth.dependencies import get_current_user, require_role

    @router.get("/protected")
    async def my_route(user: User = Depends(get_current_user)):
        ...

    @router.post("/action")
    async def analyst_action(
        user: User = Depends(require_role("analyst")),
    ):
        ...
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from services.auth.service import decode_access_token

# ── Token extraction ───────────────────────────────────────────────────

_security_scheme = HTTPBearer(auto_error=False)

# ── Role hierarchy ────────────────────────────────────────────────────
# Higher index = more privileges
_ROLE_HIERARCHY: dict[str, int] = {
    "viewer": 0,
    "analyst": 1,
    "admin": 2,
}

_VALID_ROLES = frozenset(_ROLE_HIERARCHY.keys())


# ── Dependencies ───────────────────────────────────────────────────────


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_security_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate the Bearer token and return the authenticated user.

    Raises ``401 UNAUTHORIZED`` if the token is missing, invalid, or
    the user does not exist or is inactive.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required — provide a Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = decode_access_token(credentials.credentials)
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id: str | None = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
        )

    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    return user


def require_role(minimum_role: str):
    """Factory that returns a dependency enforcing a minimum role level.

    Example::

        @router.post("/ingest")
        async def ingest(user: User = Depends(require_role("analyst"))):
            ...

    Role hierarchy: viewer < analyst < admin
    """
    if minimum_role not in _VALID_ROLES:
        raise ValueError(f"Invalid role '{minimum_role}'. Valid roles: {sorted(_VALID_ROLES)}")

    min_level = _ROLE_HIERARCHY[minimum_role]

    async def _role_checker(user: User = Depends(get_current_user)) -> User:
        user_level = _ROLE_HIERARCHY.get(user.role, -1)
        if user_level < min_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Insufficient permissions. "
                    f"Required role at least '{minimum_role}', "
                    f"user has '{user.role}'"
                ),
            )
        return user

    return _role_checker


def get_permissions_for_role(role: str) -> list[str]:
    """Return a list of permission strings for a given role."""
    perms: dict[str, list[str]] = {
        "viewer": [
            "incidents:read",
            "entities:read",
            "investigations:read",
        ],
        "analyst": [
            "incidents:read",
            "incidents:write",
            "entities:read",
            "investigations:read",
            "investigations:write",
            "alerts:ingest",
            "decisions:write",
        ],
        "admin": [
            "incidents:read",
            "incidents:write",
            "entities:read",
            "investigations:read",
            "investigations:write",
            "alerts:ingest",
            "decisions:write",
            "users:manage",
            "auth:admin",
        ],
    }
    return perms.get(role, [])

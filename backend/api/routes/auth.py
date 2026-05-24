"""Auth routes — user registration, login, and current-user info.

All routes under ``/api/routes/auth``.

* ``POST /auth/register`` — create a new user account (open for bootstrap)
* ``POST /auth/login`` — authenticate and receive a JWT
* ``GET /auth/me`` — return current user details (requires auth)
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.auth import (
    CurrentUserResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from services.auth import (
    create_access_token,
    get_current_user,
    get_permissions_for_role,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Create a new user account.

    The account is created with the ``analyst`` role by default.
    In production, restrict this endpoint behind an admin token.
    """
    # ── Check for existing user ──────────────────────────────────────
    stmt = select(User).where(User.email == payload.email)
    result = await db.execute(stmt)
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    # ── Create user ──────────────────────────────────────────────────
    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        display_name=payload.display_name or payload.email.split("@")[0],
        role="analyst",
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    logger.info(
        "User registered",
        extra={
            "event": "auth.register",
            "user_id": user.id,
            "email": user.email,
            "role": user.role,
        },
    )

    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate with email + password and receive a JWT access token.

    The token should be sent as ``Authorization: Bearer <token>`` on
    subsequent requests.
    """
    # ── Look up user ─────────────────────────────────────────────────
    stmt = select(User).where(User.email == payload.email)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    # ── Issue token ──────────────────────────────────────────────────
    token, expires_in = create_access_token(
        subject=user.id,
        role=user.role,
    )

    logger.info(
        "User logged in",
        extra={
            "event": "auth.login",
            "user_id": user.id,
            "email": user.email,
            "role": user.role,
        },
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
    )


@router.get("/me", response_model=CurrentUserResponse)
async def get_me(
    user: User = Depends(get_current_user),
) -> CurrentUserResponse:
    """Return the currently authenticated user's profile and permissions."""
    return CurrentUserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        permissions=get_permissions_for_role(user.role),
    )

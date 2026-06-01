"""Pydantic schemas for authentication (login, register, tokens)."""

from datetime import datetime

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    """Payload for creating a new user account."""

    email: str = Field(..., max_length=255, description="User email address")
    password: str = Field(..., min_length=8, max_length=128, description="Password (min 8 characters)")
    display_name: str | None = Field(None, max_length=100)


class LoginRequest(BaseModel):
    """Payload for JWT token acquisition."""

    email: str = Field(..., max_length=255)
    password: str = Field(..., max_length=128)


class TokenResponse(BaseModel):
    """JWT token returned on successful authentication."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    """Public representation of a user (no password)."""

    id: str
    email: str
    display_name: str | None = None
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UpdateUserRequest(BaseModel):
    """Payload for updating the current user's profile."""

    display_name: str | None = Field(None, max_length=100, description="New display name")


class CurrentUserResponse(BaseModel):
    """Current user details returned from /auth/me."""

    id: str
    email: str
    display_name: str | None = None
    role: str
    permissions: list[str] = []


class UserListItem(BaseModel):
    """Lightweight user representation for dropdowns and assignment."""

    id: str
    email: str
    display_name: str | None = None
    role: str

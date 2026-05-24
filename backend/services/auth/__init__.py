"""Auth package — JWT authentication and RBAC."""

from services.auth.service import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from services.auth.dependencies import (
    get_current_user,
    get_permissions_for_role,
    require_role,
)

__all__ = [
    "create_access_token",
    "decode_access_token",
    "hash_password",
    "verify_password",
    "get_current_user",
    "require_role",
    "get_permissions_for_role",
]

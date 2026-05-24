"""Tests for the JWT secret startup gate in core.config.

Verifies the Settings model_validator correctly:
- Rejects an empty jwt_secret
- Rejects the default placeholder "change-me-in-production"
- Accepts a valid custom secret
"""

import pytest

from core.config import Settings


def test_empty_secret_raises():
    """An empty jwt_secret should raise EnvironmentError."""
    with pytest.raises(EnvironmentError, match="JWT_SECRET is empty"):
        Settings(jwt_secret="")


def test_default_placeholder_raises():
    """The default 'change-me-in-production' should raise EnvironmentError."""
    with pytest.raises(EnvironmentError, match="JWT_SECRET is still set to the default"):
        Settings(jwt_secret="change-me-in-production")


def test_valid_secret_passes():
    """A strong custom jwt_secret should pass validation."""
    s = Settings(jwt_secret="a3f8c2e1b7d94f6a8e0c5d2b7f9a1e3c8d4f6a7b9e0c2d4f6a8b0c2d4e6f8a0")
    assert s.jwt_secret == "a3f8c2e1b7d94f6a8e0c5d2b7f9a1e3c8d4f6a7b9e0c2d4f6a8b0c2d4e6f8a0"

"""Mention parsing — detects @username patterns in text and resolves them to users.

Uses a regex approach that matches ``@`` followed by a valid username pattern.
The pattern matches:
* ``@user``
* ``@user.name``
* ``@user_name``
* ``@display.name`` (with dots and hyphens)

Email-like patterns (``@domain.tld``) are excluded to avoid false positives.
"""

from __future__ import annotations

import re
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User

logger = logging.getLogger(__name__)

# Matches @username — alphanumeric, dots, hyphens, underscores (2-50 chars)
# Negative lookbehind ensures we don't match email addresses (@domain.tld)
_MENTION_RE = re.compile(
    r"(?<![a-zA-Z0-9.])@([a-zA-Z][a-zA-Z0-9._-]{1,49})(?![a-zA-Z0-9])"
)


class MentionParser:
    """Parses @mentions from text and resolves them to User objects."""

    @staticmethod
    def extract_mentions(text: str) -> list[str]:
        """Extract unique @username mentions from text.

        Args:
            text: The text to parse for @mentions.

        Returns:
            A list of unique mentioned usernames (without the @ prefix).
        """
        matches = _MENTION_RE.findall(text)
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for username in matches:
            lower = username.lower()
            if lower not in seen:
                seen.add(lower)
                unique.append(username)
        return unique

    @staticmethod
    async def resolve_mentions(
        db: AsyncSession,
        usernames: list[str],
    ) -> list[User]:
        """Resolve a list of usernames to User objects.

        Matches against ``display_name`` (case-insensitive) since that's
        the human-readable identifier analysts use in comments.

        Args:
            db: Database session.
            usernames: List of mentioned username strings.

        Returns:
            List of matching User objects (only active users).
        """
        if not usernames:
            return []

        from sqlalchemy import or_

        # Build case-insensitive filters for each username
        filters = [
            User.display_name.ilike(username) for username in usernames
        ]
        stmt = (
            select(User)
            .where(or_(*filters))
            .where(User.is_active.is_(True))
        )
        result = await db.execute(stmt)
        users = list(result.scalars().all())

        logger.debug(
            "Resolved %d/%d mentioned usernames to users",
            len(users),
            len(usernames),
        )
        return users

    @staticmethod
    async def parse_and_resolve(
        db: AsyncSession,
        text: str,
    ) -> list[User]:
        """Convenience: extract mentions from text and resolve to users.

        Args:
            db: Database session.
            text: The text to parse.

        Returns:
            List of active User objects matching @mentions in the text.
        """
        usernames = MentionParser.extract_mentions(text)
        return await MentionParser.resolve_mentions(db, usernames)

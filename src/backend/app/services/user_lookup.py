"""Find users by a fragment of their name or email.

Used when someone has to be chosen as an assignee. "john" matches every John
and every address containing john, so the caller can tell them apart by email.
"""

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import User

# A real question must not be treated as a person's name.
_SKIP = frozenset(
    {
        "a",
        "an",
        "can",
        "could",
        "help",
        "how",
        "please",
        "priority",
        "status",
        "the",
        "ticket",
        "tickets",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
    }
)
_PREFIX = re.compile(r"^(?:assign(?:ee)?(?:\s+to)?|for|find|lookup)\s+(.+)$", re.IGNORECASE)

MAX_CHOICES = 8


def search_users(db: Session, query: str) -> list[User]:
    """Users whose name or email contains query. An empty query returns everyone."""
    stmt = select(User).order_by(User.name, User.email)
    text = query.strip()
    if text:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = f"%{escaped}%"
        stmt = stmt.where(
            or_(User.name.ilike(term, escape="\\"), User.email.ilike(term, escape="\\"))
        )
    return list(db.scalars(stmt).all())


def people_query(text: str) -> str | None:
    """The name or email to look up, or None when the text is a normal question.

    A lookup is a short phrase with no question mark, optionally starting with
    "assign to", "for", or "find". "john" and "assign to john" both qualify.
    "What statuses can a ticket have?" does not.
    """
    text = " ".join(text.split())
    prefix = _PREFIX.match(text)
    if prefix:
        text = prefix.group(1).strip()
    if not text or "?" in text or len(text) > 60:
        return None
    words = text.split()
    if not words or len(words) > 3:
        return None
    if any(word.lower() in _SKIP for word in words):
        return None
    return text

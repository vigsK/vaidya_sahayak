"""Time helpers. Stored times are naive UTC; anything sent out or computed in a time zone is aware.

Imports nothing from the project, so backend/models.py can use it.
"""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Now, as naive UTC like every stored time."""
    return datetime.now(UTC).replace(tzinfo=None)


def aware(dt: datetime | None) -> datetime | None:
    """A stored (naive UTC) time with its zone, so nobody reads it as local time."""
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def to_utc(local: datetime) -> datetime:
    """A time in any zone as naive UTC, ready to store."""
    return local.astimezone(UTC).replace(tzinfo=None)

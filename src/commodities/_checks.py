"""Input checks shared by every market. They refuse values that could mean two things."""

from __future__ import annotations

import datetime as dt


def require_date(value: dt.date, name: str) -> None:
    # A datetime is a date to Python, and would carry a time nobody asked about.
    if isinstance(value, dt.datetime) or not isinstance(value, dt.date):
        raise TypeError(f"{name} must be a datetime.date, not {type(value).__name__}")


def require_aware(value: dt.datetime, name: str) -> dt.datetime:
    """The instant in UTC. A time with no timezone is refused: on clock-change days it names two instants or none."""
    if not isinstance(value, dt.datetime):
        raise TypeError(f"{name} must be a datetime.datetime, not {type(value).__name__}")
    if value.utcoffset() is None:
        raise ValueError(f"{name} has no timezone; attach one, such as datetime.UTC or ZoneInfo('Europe/London')")
    return value.astimezone(dt.UTC)

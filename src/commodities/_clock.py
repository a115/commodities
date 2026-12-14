"""Local clock times as instants, shared by every market."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo


def clock_time(day: dt.date, hour: int, timezone: ZoneInfo) -> dt.datetime:
    """When the clocks there show this hour, in UTC: the first time, if they show it twice."""
    return dt.datetime.combine(day, dt.time(hour), timezone).astimezone(dt.UTC)

"""Input checks shared by every market. They refuse values that could mean two things, or nothing."""

from __future__ import annotations

import datetime as dt
import math
import numbers
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal
from typing import TypeVar

_Kind = TypeVar("_Kind")


def require_date(value: dt.date, name: str) -> None:
    # A datetime is a date to Python, and would carry a time nobody asked about.
    if isinstance(value, dt.datetime) or not isinstance(value, dt.date):
        raise TypeError(f"{name} must be a datetime.date, not {type(value).__name__}")


def require_aware(value: dt.datetime, name: str) -> dt.datetime:
    """The instant in UTC. Refuses a time with no timezone, and a local time the clocks skipped."""
    if not isinstance(value, dt.datetime):
        raise TypeError(f"{name} must be a datetime.datetime, not {type(value).__name__}")
    if value.tzinfo is dt.UTC:  # already what is wanted, and most long lists of times are
        return value
    if value.utcoffset() is None:
        raise ValueError(f"{name} has no timezone; attach one, such as datetime.UTC or ZoneInfo('Europe/London')")
    utc = value.astimezone(dt.UTC)
    # Python gives a skipped local time an offset without complaint. Going to UTC and back shows it: the clock reads
    # something else. A repeated local time comes back unchanged, so `fold` still chooses between the two.
    if utc.astimezone(value.tzinfo).replace(tzinfo=None) != value.replace(tzinfo=None):
        raise ValueError(f"{name} {value.isoformat()} never happened: the clocks in {value.tzinfo} skipped it")
    return utc


def require_number(value: float | Decimal, name: str) -> None:
    """Refuses True and False, which Python counts as 1 and 0, and NaN and infinity."""
    if isinstance(value, bool) or not isinstance(value, (numbers.Real, Decimal)):
        raise TypeError(f"{name} must be a number, not {type(value).__name__}")
    if not (value.is_finite() if isinstance(value, Decimal) else math.isfinite(value)):
        raise ValueError(f"{name} must be a finite number, not {value}")


def require_one_kind(values: Iterable[float | Decimal], name: str) -> bool:
    """Whether they are Decimals. Refuses a mixture of those and floats, as Python does when it adds them."""
    kinds = set()
    for value in values:
        require_number(value, name)
        kinds.add(isinstance(value, Decimal))
    if len(kinds) > 1:
        raise TypeError(f"every {name} must be a Decimal, or none")
    return kinds == {True}


def require_decimal(value: Decimal, name: str) -> None:
    """Money is worked out in Decimal only, so that a penny stays a penny."""
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal, not {type(value).__name__}")
    require_number(value, name)


def require_int(value: int, name: str) -> None:
    """Refuses True and False, which Python counts as 1 and 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, not {type(value).__name__}")


def require_a(value: object, kind: type, name: str) -> None:
    """Refuses something that would pass for what is wanted: a day has a start and an end, as a half hour does."""
    if not isinstance(value, kind):
        a = "an" if kind.__name__[0] in "AEIOU" else "a"
        raise TypeError(f"{name} must be {a} {kind.__name__}, not {type(value).__name__}")


def require_each(values: Iterable[_Kind], kind: type[_Kind], name: str) -> tuple[_Kind, ...]:
    listed = tuple(values)
    for value in listed:
        require_a(value, kind, name)
    return listed


def require_above_zero(value: Decimal, name: str) -> None:
    require_decimal(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be above zero, not {value}")


def require_once(keys: Iterable[object], name: str) -> None:
    """Refuses a repeat, which would be counted twice."""
    if repeats := [key for key, times in Counter(keys).items() if times > 1]:
        raise ValueError(f"each {name} must appear once, not {repeats[0]} again")

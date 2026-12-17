"""Prices and volumes matched to the periods of a delivery: shared by prices and settlement."""

from __future__ import annotations

import datetime as dt
from bisect import bisect_left
from collections.abc import Iterable
from decimal import Decimal
from typing import TypeVar

from commodities._checks import require_aware, require_once
from commodities.power.delivery import Delivery

_Number = TypeVar("_Number", bound=float | Decimal)


def in_periods(
    delivery: Delivery, values: Iterable[tuple[dt.datetime, _Number]], minutes: int, name: str
) -> tuple[list[dt.datetime], dict[dt.datetime, _Number]]:
    """When each period of the delivery starts, in order, and its value. Refuses a period with none, or two."""
    periods = [period.start for period in delivery.split(minutes)]
    require_hours(delivery, "delivery")
    given = [(require_aware(start, "start"), price) for start, price in values]
    require_once((start for start, _ in given), "start")  # in UTC, where an hour that the clocks repeat is two
    length = dt.timedelta(minutes=minutes)
    inside = {start: price for start, price in given if overlaps(delivery, start, start + length)}
    if missing := [start for start in periods if start not in inside]:
        raise ValueError(f"{len(missing)} of {len(periods)} periods have no {name}, the first at {missing[0]}")
    if len(inside) > len(periods):
        astray = min(inside.keys() - set(periods))
        raise ValueError(f"the {name} at {astray} must start with a period of {minutes} minutes")
    return periods, inside


def overlaps(delivery: Delivery, start: dt.datetime, end: dt.datetime) -> bool:
    before = bisect_left(delivery.intervals, end, key=lambda interval: interval.start)
    return before > 0 and start < delivery.intervals[before - 1].end


def require_hours(delivery: Delivery, name: str) -> None:
    if not delivery.intervals:
        raise ValueError(f"the {name} must have at least one hour")

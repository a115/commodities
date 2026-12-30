"""The hours a contract covers and the days it covers them on: shared by power and gas.

Import these from `commodities.power.delivery` or `commodities.gas.delivery`, which say how each market counts hours.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple, overload

from commodities._checks import require_a, require_aware, require_date, require_int, require_number, require_once

DAY = dt.timedelta(days=1)
HOUR = dt.timedelta(hours=1)


class Interval(NamedTuple):
    """A stretch of time, in UTC. The end is not included."""

    start: dt.datetime
    end: dt.datetime


@dataclass(frozen=True, slots=True)
class Delivery:
    """The hours a contract covers. Get one from an exchange or a hub, such as `EEX_EUROPE` or `TTF`, or from intervals.

    - `intervals`: each unbroken stretch, in order. Base over a month is one. Peak is one for each weekday.

    Your own can be in any timezone. They are kept in UTC, and those that touch become one.

    Raises ValueError for intervals that overlap, are out of order, or are not a whole number of hours, at least one.
    Also for a time that has no timezone, or that the clocks skipped. Raises TypeError for a time that is not a
    datetime.
    """

    intervals: tuple[Interval, ...]

    def __post_init__(self) -> None:
        joined: list[Interval] = []
        for given in self.intervals:
            start, end = (require_aware(time, name) for time, name in zip(given, Interval._fields, strict=True))
            if end <= start or (end - start) % HOUR:
                raise ValueError(f"{start} to {end} must be a whole number of hours, at least one")
            if joined and start < joined[-1].end:
                raise ValueError(f"the interval from {start} must not start before the last one ends")
            if joined and start == joined[-1].end:
                start = joined.pop().start
            joined.append(Interval(start, end))
        object.__setattr__(self, "intervals", tuple(joined))

    @property
    def start(self) -> dt.datetime:
        """When delivery starts, in UTC. Raises ValueError if there are no hours, such as peak at a weekend."""
        return self._some()[0].start

    @property
    def end(self) -> dt.datetime:
        """When delivery ends, in UTC. Raises ValueError if there are no hours, such as peak at a weekend."""
        return self._some()[-1].end

    @property
    def hours(self) -> int:
        """How many hours there are, as time passes: a day when the clocks change has 23 or 25."""
        return sum((end - start for start, end in self.intervals), dt.timedelta(0)) // HOUR

    @overload
    def mwh(self, mw: float) -> float: ...
    @overload
    def mwh(self, mw: Decimal) -> Decimal: ...
    def mwh(self, mw: float | Decimal) -> float | Decimal:
        """The energy at a constant rate. Below zero if `mw` is, as for something sold.

        Nothing is rounded: a Decimal keeps the digits of your decimal context, 28 unless changed.

        Raises ValueError if `mw` is NaN or infinite. Raises TypeError if it is not a number.
        """
        require_number(mw, "mw")
        return mw * self.hours

    def split(self, minutes: int) -> tuple[Interval, ...]:
        """Every period of 15, 30 or 60 minutes, in order.

        Germany settles in quarter hours and Britain in half hours. `SettlementPeriod.containing(period.start)`, from
        `commodities.power.gb`, gives the British number of a half hour.

        Raises ValueError for any other length. Raises TypeError for a length that is not an int.

        >>> from commodities.power.delivery import EEX_GERMANY
        >>> len(EEX_GERMANY.base([dt.date(2027, 10, 31)]).split(15))
        100
        """
        require_int(minutes, "minutes")
        if minutes not in {15, 30, 60}:
            raise ValueError(f"minutes must be 15, 30 or 60, not {minutes}")
        step = dt.timedelta(minutes=minutes)
        return tuple(
            Interval(start + n * step, start + (n + 1) * step)
            for start, end in self.intervals
            for n in range((end - start) // step)
        )

    def overlap(self, other: Delivery) -> Delivery:
        """The hours that are in both, such as the part of a year that is in March. It has no hours if none are.

        Raises ValueError if they share part of an hour, which only intervals of your own can. Raises TypeError for
        anything but a Delivery.

        >>> from commodities.power.delivery import EEX_EUROPE
        >>> EEX_EUROPE.peak(year(2027)).overlap(EEX_EUROPE.base(month(2027, 3))).hours
        276
        """
        require_a(other, Delivery, "other")
        shared = []
        ours, theirs = list(self.intervals[::-1]), list(other.intervals[::-1])
        while ours and theirs:
            start, end = max(ours[-1].start, theirs[-1].start), min(ours[-1].end, theirs[-1].end)
            shared.append((start, end))
            (ours if ours[-1].end == end else theirs).pop()
        return from_pieces(shared)

    def _some(self) -> tuple[Interval, ...]:
        if not self.intervals:
            raise ValueError("there are no delivery hours on these days")
        return self.intervals


def in_order(on: Iterable[dt.date]) -> list[dt.date]:
    """The days in order. Refuses a repeat, which would be delivered twice."""
    listed = list(on)
    for day in listed:
        require_date(day, "day")
    require_once(listed, "day")
    return sorted(listed)


def from_pieces(pieces: Iterable[tuple[dt.datetime, dt.datetime]]) -> Delivery:
    """Leaves out pieces with no length, such as an hour that the clocks skip."""
    return Delivery(tuple(Interval(start, end) for start, end in pieces if start < end))


def days(first: dt.date, last: dt.date) -> tuple[dt.date, ...]:
    """Every day from the first to the last, both included.

    Raises ValueError if the last is before the first. Raises TypeError for anything that is not a date.
    """
    require_date(first, "first")
    require_date(last, "last")
    if last < first:
        raise ValueError(f"the last day, {last}, is before the first, {first}")
    return tuple(first + n * DAY for n in range((last - first).days + 1))


def week(year: int, number: int) -> tuple[dt.date, ...]:
    """Monday to Sunday of a numbered week (ISO 8601). Week 1 is the one with the year's first Thursday.

    Raises ValueError for a week the year does not have. Raises TypeError for anything that is not an int.

    >>> week(2027, 1)[0], week(2026, 53)[-1]
    (datetime.date(2027, 1, 4), datetime.date(2027, 1, 3))
    """
    require_int(year, "year")
    require_int(number, "week")
    monday = dt.date.fromisocalendar(year, number, 1)
    return days(monday, monday + 6 * DAY)


def weekend(year: int, number: int) -> tuple[dt.date, ...]:
    """Saturday and Sunday of a numbered week.

    Raises ValueError for a week the year does not have. Raises TypeError for anything that is not an int.
    """
    return week(year, number)[5:]


def month(year: int, number: int) -> tuple[dt.date, ...]:
    """Every day of a calendar month.

    Raises ValueError for a month that is not 1 to 12. Raises TypeError for anything that is not an int.
    """
    return _months(year, require_from_1(number, 12, "month"), 1)


def quarter(year: int, number: int) -> tuple[dt.date, ...]:
    """Every day of three months. Quarter 1 starts in January.

    Raises ValueError for a quarter that is not 1 to 4. Raises TypeError for anything that is not an int.
    """
    return _months(year, 3 * require_from_1(number, 4, "quarter") - 2, 3)


def summer(year: int) -> tuple[dt.date, ...]:
    """April to September. Raises TypeError for a year that is not an int."""
    return _months(year, 4, 6)


def winter(year: int) -> tuple[dt.date, ...]:
    """October to March, named after the year it starts. Raises TypeError for a year that is not an int.

    >>> winter(2027)[-1]
    datetime.date(2028, 3, 31)
    """
    return _months(year, 10, 6)


def year(number: int) -> tuple[dt.date, ...]:
    """Every day of a calendar year. Raises TypeError for a year that is not an int."""
    return _months(number, 1, 12)


def _months(year: int, first: int, count: int) -> tuple[dt.date, ...]:
    require_int(year, "year")
    later, month = divmod(first - 1 + count, 12)
    return days(dt.date(year, first, 1), dt.date(year + later, month + 1, 1) - DAY)


def require_from_1(number: int, last: int, name: str) -> int:
    require_int(number, name)
    if not 1 <= number <= last:
        raise ValueError(f"{name} must be 1 to {last}, not {number}")
    return number

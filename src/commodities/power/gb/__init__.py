"""Electricity in Great Britain: settlement days and settlement periods.

Rules, from the Balancing and Settlement Code (BSC), Section X:

- a Settlement Day runs from 00:00 to 24:00 (Annex X-1), which is UK local time;
- a Settlement Period is 30 minutes from the start of a half hour, and the first begins at 00:00 (Annex X-2, 4.3).

Numbered from 1, that gives a day 48 periods, 46 when the clocks go forward and 50 when they go back.

Sources: https://bscdocs.elexon.co.uk/bsc/bsc-section-x-1-general-glossary
         https://bscdocs.elexon.co.uk/bsc/bsc-section-x-2-technical-glossary
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import overload
from zoneinfo import ZoneInfo

from commodities._checks import require_aware, require_date, require_number

__all__ = ["PERIOD_LENGTH", "TIMEZONE", "SettlementPeriod", "mw_to_mwh", "period_count", "settlement_periods"]

TIMEZONE = ZoneInfo("Europe/London")
PERIOD_LENGTH = dt.timedelta(minutes=30)


def _midnight(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(0), TIMEZONE).astimezone(dt.UTC)


def period_count(settlement_date: dt.date) -> int:
    """How many settlement periods the day has: 46, 48 or 50.

    Raises TypeError for a datetime, because a settlement day is a date.
    """
    require_date(settlement_date, "settlement_date")
    length = _midnight(settlement_date + dt.timedelta(days=1)) - _midnight(settlement_date)
    return length // PERIOD_LENGTH


@dataclass(frozen=True, order=True, slots=True)
class SettlementPeriod:
    """One half hour of a settlement day.

    >>> SettlementPeriod(dt.date(2026, 10, 25), 5).start.isoformat()
    '2026-10-25T01:00:00+00:00'

    Raises ValueError for a number the day does not have, so period 47 is an error on the day the clocks go forward.
    Raises TypeError for a number that is not an int, or a date that is not a date.
    """

    settlement_date: dt.date
    number: int

    def __post_init__(self) -> None:
        if isinstance(self.number, bool) or not isinstance(self.number, int):
            raise TypeError(f"number must be an int, not {type(self.number).__name__}")
        last = period_count(self.settlement_date)
        if not 1 <= self.number <= last:
            raise ValueError(f"{self.settlement_date} has settlement periods 1 to {last}, not {self.number}")

    @classmethod
    def containing(cls, instant: dt.datetime) -> SettlementPeriod:
        """The period an instant falls in. The instant a period ends belongs to the next one.

        Raises ValueError for a time with no timezone, or a local time the clocks skipped. Raises TypeError for anything
        that is not a datetime.
        """
        utc = require_aware(instant, "instant")
        day = utc.astimezone(TIMEZONE).date()
        return cls(day, (utc - _midnight(day)) // PERIOD_LENGTH + 1)

    @property
    def start(self) -> dt.datetime:
        """When the period starts, in UTC."""
        return _midnight(self.settlement_date) + (self.number - 1) * PERIOD_LENGTH

    @property
    def end(self) -> dt.datetime:
        """When the period ends, in UTC. Not included in the period."""
        return self.start + PERIOD_LENGTH

    @property
    def start_local(self) -> dt.datetime:
        """When the period starts, in UK local time with its UTC offset."""
        return self.start.astimezone(TIMEZONE)

    def next(self) -> SettlementPeriod:
        """The period that follows, on the next day if this is the last."""
        return self.containing(self.end)


def settlement_periods(settlement_date: dt.date) -> tuple[SettlementPeriod, ...]:
    """Every settlement period of the day, in order.

    Raises TypeError for a datetime, because a settlement day is a date.
    """
    return tuple(SettlementPeriod(settlement_date, n) for n in range(1, period_count(settlement_date) + 1))


@overload
def mw_to_mwh(mw: float, periods: int = 1) -> float: ...
@overload
def mw_to_mwh(mw: Decimal, periods: int = 1) -> Decimal: ...
def mw_to_mwh(mw: float | Decimal, periods: int = 1) -> float | Decimal:
    """The energy a constant rate delivers over a number of GB settlement periods, each half an hour.

    Only for GB: a market with quarter-hour periods needs its own.

    Raises ValueError if `mw` is NaN or infinite, or if `periods` is not a whole number, zero or more. Raises TypeError
    if `mw` is not a number.

    >>> mw_to_mwh(Decimal(2), period_count(dt.date(2026, 3, 29)))
    Decimal('46')
    """
    require_number(mw, "mw")
    if isinstance(periods, bool) or not isinstance(periods, int) or periods < 0:
        raise ValueError("periods must be a whole number of settlement periods, zero or more")
    return mw * periods / 2

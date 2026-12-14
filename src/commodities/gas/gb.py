"""Natural gas in Great Britain: the gas day and the therm.

Rules:

- A gas day runs from 05:00 to 05:00 UK local time and is named after the day it starts. It ran from 06:00 before
  1 October 2015 (Uniform Network Code modification 0461). Earlier days are refused here.
  Source: https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf
- A therm is 105.505585257348 megajoules (Units of Measurement Regulations 1995, Schedule).
  Source: https://www.legislation.gov.uk/uksi/1995/1804/schedule/made

The clocks change at 01:00 UTC on a Sunday, inside the gas day that began on Saturday. So the short and long gas days
are Saturdays, while the short and long power days are Sundays.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import overload
from zoneinfo import ZoneInfo

from commodities._checks import require_aware, require_date, require_number
from commodities._clock import clock_time

__all__ = [
    "FIRST_GAS_DAY",
    "MWH_PER_THERM",
    "TIMEZONE",
    "GasDay",
    "gbp_per_mwh_to_pence_per_therm",
    "mwh_to_therms",
    "pence_per_therm_to_gbp_per_mwh",
    "therms_to_mwh",
]

TIMEZONE = ZoneInfo("Europe/London")
FIRST_GAS_DAY = dt.date(2015, 10, 1)
STARTS_AT = dt.time(5)

MWH_PER_THERM = Decimal("0.02930710701593")
"""Exact: 105.505585257348 MJ divided by 3,600 MJ per MWh."""


def _five_oclock(day: dt.date) -> dt.datetime:
    return clock_time(day, STARTS_AT.hour, TIMEZONE)


@dataclass(frozen=True, order=True, slots=True)
class GasDay:
    """One gas day, named after the date it starts.

    Raises ValueError before 1 October 2015, when gas days started at 06:00. Raises TypeError for a datetime.

    >>> GasDay(dt.date(2026, 3, 28)).hours
    23
    """

    date: dt.date

    def __post_init__(self) -> None:
        require_date(self.date, "date")
        if self.date < FIRST_GAS_DAY:
            raise ValueError(f"gas days before {FIRST_GAS_DAY} ran from 06:00 and are not covered")

    @classmethod
    def containing(cls, instant: dt.datetime) -> GasDay:
        """The gas day an instant falls in. The instant a gas day ends belongs to the next one.

        Raises ValueError for a time with no timezone, a local time the clocks skipped, or a gas day before
        1 October 2015. Raises TypeError for anything that is not a datetime.
        """
        local = require_aware(instant, "instant").astimezone(TIMEZONE)
        return cls(local.date() if local.hour >= STARTS_AT.hour else local.date() - dt.timedelta(days=1))

    @property
    def start(self) -> dt.datetime:
        """When the gas day starts, in UTC."""
        return _five_oclock(self.date)

    @property
    def end(self) -> dt.datetime:
        """When the gas day ends, in UTC. Not included in the gas day."""
        return _five_oclock(self.date + dt.timedelta(days=1))

    @property
    def hours(self) -> int:
        """How long the gas day is: 23, 24 or 25 hours."""
        return (self.end - self.start) // dt.timedelta(hours=1)


# Each conversion answers in Decimal if it was given a Decimal, and in float if it was given an int or a float.
# Nothing is rounded: a Decimal division keeps the digits of the caller's decimal context, 28 unless changed.


@overload
def therms_to_mwh(therms: float) -> float: ...
@overload
def therms_to_mwh(therms: Decimal) -> Decimal: ...
def therms_to_mwh(therms: float | Decimal) -> float | Decimal:
    """An amount of gas in therms, as MWh.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.
    """
    require_number(therms, "therms")
    return therms * MWH_PER_THERM if isinstance(therms, Decimal) else therms * float(MWH_PER_THERM)


@overload
def mwh_to_therms(mwh: float) -> float: ...
@overload
def mwh_to_therms(mwh: Decimal) -> Decimal: ...
def mwh_to_therms(mwh: float | Decimal) -> float | Decimal:
    """An amount of gas in MWh, as therms.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.
    """
    require_number(mwh, "mwh")
    return mwh / MWH_PER_THERM if isinstance(mwh, Decimal) else mwh / float(MWH_PER_THERM)


@overload
def pence_per_therm_to_gbp_per_mwh(price: float) -> float: ...
@overload
def pence_per_therm_to_gbp_per_mwh(price: Decimal) -> Decimal: ...
def pence_per_therm_to_gbp_per_mwh(price: float | Decimal) -> float | Decimal:
    """A gas price in pence per therm, as pounds per MWh.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.

    >>> round(pence_per_therm_to_gbp_per_mwh(Decimal(70)), 2)
    Decimal('23.88')
    """
    require_number(price, "price")
    return price / 100 / MWH_PER_THERM if isinstance(price, Decimal) else price / 100 / float(MWH_PER_THERM)


@overload
def gbp_per_mwh_to_pence_per_therm(price: float) -> float: ...
@overload
def gbp_per_mwh_to_pence_per_therm(price: Decimal) -> Decimal: ...
def gbp_per_mwh_to_pence_per_therm(price: float | Decimal) -> float | Decimal:
    """A gas price in pounds per MWh, as pence per therm.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.
    """
    require_number(price, "price")
    return price * 100 * MWH_PER_THERM if isinstance(price, Decimal) else price * 100 * float(MWH_PER_THERM)

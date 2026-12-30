"""Which hours a gas contract covers, and how much gas that is.

Gas is delivered at the same rate all day and all night, so there is no peak. What matters is when the day starts. A gas
day is named after the date it starts on, and a month is every gas day from the 1st to the last:

- `TTF`, the Dutch hub, and `THE`, the German one: 06:00 to 06:00, Central European time.
  Source: Commission Regulation (EU) 2017/459, Article 3(16): 05:00 to 05:00 UTC in winter, and 04:00 to 04:00 when
  daylight saving applies. Before it, Regulation (EU) No 984/2013, Article 3(7), in force from 1 November 2015.
  https://eur-lex.europa.eu/eli/reg/2017/459/oj
  https://eur-lex.europa.eu/eli/reg/2013/984/oj
  And ICE Endex's specification of the Dutch TTF Natural Gas Futures; EEX Contract Specifications 0106a, 20 November
  2026, 1.2.3 and 1.2.5.
  https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures
  https://www.eex.com/fileadmin/EEX/Downloads/Rules/Contract_Specifications/20261120_EEX_Contract_Spezifications_0106a_E_FINAL.pdf
- `NBP`, the British hub: 05:00 to 05:00, UK time. `commodities.gas.gb` has the source.

These are the same hours, because Britain's clock is an hour behind, and both clocks change at the same moment. That
is early on a Sunday, inside the gas day that began on Saturday. So the short gas day is a Saturday, and the short power
day is a Sunday:

>>> from commodities.power.delivery import EEX_EUROPE
>>> saturday, sunday = dt.date(2027, 3, 27), dt.date(2027, 3, 28)
>>> TTF.delivery([saturday]).hours, EEX_EUROPE.base([saturday]).hours
(23, 24)
>>> TTF.delivery([sunday]).hours, EEX_EUROPE.base([sunday]).hours
(24, 23)

A month of gas has as many hours as a month of power, but starts and ends six hours later in Germany. So the two have
the same total and don't cover the same time:

>>> gas, power = TTF.delivery(month(2027, 3)), EEX_EUROPE.base(month(2027, 3))
>>> gas.hours, power.hours, gas.overlap(power).hours
(743, 743, 737)

TTF and THE are sold in MW, so the energy depends on the hours. One lot is 1 MW:

>>> march = month(2027, 3)
>>> TTF.delivery(march).mwh(5)  # five lots
3715

NBP is sold in thousands of therms a day, and a day of 23 hours has as many therms as any other. So count its days, not
its hours. Five lots are 5,000 therms a day:

>>> 5_000 * len(march)
155000

A gas year is a winter and the summer after it:

>>> TTF.delivery(winter(2026) + summer(2027)).hours
8760

Other gas contracts count their quantity in other ways. EEX sells French gas in MWh a day, for example, and a day of its
Italian (PSV) contract is 24 MWh for each MW even when the clocks change (0106a, 1.2.1.1 and 1.2.5). This works out
which hours a delivery covers. It doesn't say how big an exchange's lot is.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from commodities._checks import require_aware, require_date, require_int
from commodities._clock import clock_time
from commodities._delivery import (
    DAY,
    Delivery,
    Interval,
    days,
    from_pieces,
    in_order,
    month,
    quarter,
    summer,
    week,
    weekend,
    winter,
    year,
)
from commodities.gas import gb

__all__ = [
    "NBP",
    "THE",
    "TTF",
    "Delivery",
    "Hub",
    "Interval",
    "days",
    "month",
    "quarter",
    "summer",
    "week",
    "weekend",
    "winter",
    "year",
]


@dataclass(frozen=True, slots=True)
class Hub:
    """How one gas hub counts its days. `TTF`, `THE` and `NBP` are the ones we have checked.

    It says when a day starts and ends, and nothing about a contract's size or its price. A `Delivery` has whole hours,
    so a day when the clocks move by half an hour, as on Lord Howe Island, is refused.

    - `day_starts`: the hour a gas day starts, on the date it is named after.
    - `first_day`: the first gas day that these hours are known to be right for. Earlier ones are refused.

    Raises ValueError for an hour that is not 0 to 23. Raises TypeError for an hour that is not an int, a first day that
    is not a date, or a timezone that is not a ZoneInfo.
    """

    name: str
    timezone: ZoneInfo
    day_starts: int
    first_day: dt.date

    def __post_init__(self) -> None:
        if not isinstance(self.timezone, ZoneInfo):
            raise TypeError(f"timezone must be a ZoneInfo, not {type(self.timezone).__name__}")
        require_int(self.day_starts, "day_starts")
        if not 0 <= self.day_starts <= 23:  # noqa: PLR2004
            raise ValueError(f"day_starts must be an hour from 0 to 23, not {self.day_starts}")
        require_date(self.first_day, "first_day")

    def delivery(self, on: Iterable[dt.date]) -> Delivery:
        """Every hour of these gas days.

        Raises ValueError for a day given twice, or before `first_day`. Raises TypeError for anything but a date.

        >>> TTF.delivery(month(2027, 1)).start.isoformat()
        '2027-01-01T05:00:00+00:00'
        """
        listed = in_order(on)
        if listed:
            self._require_covered(listed[0])
        return from_pieces((self._start(day), self._start(day + DAY)) for day in listed)

    def day(self, instant: dt.datetime) -> dt.date:
        """The gas day an instant falls in. The instant a gas day ends belongs to the next one.

        Raises ValueError for a time with no timezone, a local time the clocks skipped, or a gas day before `first_day`.
        Raises TypeError for anything that is not a datetime.

        >>> TTF.day(dt.datetime(2027, 1, 1, 5, 59, tzinfo=TTF.timezone))
        datetime.date(2026, 12, 31)
        """
        local = require_aware(instant, "instant").astimezone(self.timezone)
        day = local.date() if local.hour >= self.day_starts else local.date() - DAY
        self._require_covered(day)
        return day

    def _start(self, day: dt.date) -> dt.datetime:
        return clock_time(day, self.day_starts, self.timezone)

    def _require_covered(self, day: dt.date) -> None:
        if day < self.first_day:
            raise ValueError(f"gas days before {self.first_day} are not covered at {self.name}, so not {day}")


_EU_RULE_APPLIES = dt.date(2015, 11, 1)

TTF = Hub("TTF", ZoneInfo("Europe/Amsterdam"), day_starts=6, first_day=_EU_RULE_APPLIES)
"""The Title Transfer Facility, the Dutch hub, whose prices most of Europe follows."""

THE = Hub("THE", ZoneInfo("Europe/Berlin"), day_starts=6, first_day=_EU_RULE_APPLIES)
"""Trading Hub Europe, the German hub."""

NBP = Hub("NBP", gb.TIMEZONE, day_starts=gb.STARTS_AT.hour, first_day=gb.FIRST_GAS_DAY)
"""The National Balancing Point, the British hub. `commodities.gas.gb.GasDay` has the same days."""

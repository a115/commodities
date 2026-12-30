"""Which hours a power contract covers, and how much energy that is.

A contract is for a shape, such as base or peak, over some days, such as a month. The hours belong to the exchange's
contract, not to the country, so each set here is named after its exchange:

- `EEX_EUROPE`: base is 00:00 to 24:00 every day, and peak is 08:00 to 20:00 from Monday to Friday. Both are in German
  time, whichever European country the future is for. `EEX_GERMANY` is another name for it.
  Source: EEX Benchmark Statements 20a, 2 September 2026, section 3, which says how the final prices are worked out.
  https://www.eex.com/fileadmin/EEX/Downloads/Trading/Benchmark/20260902_Benchmark_Statements_020a.pdf
  And EEX Contract Specifications 0106a, 20 November 2026, 1.1.3, 1.1.7 and 2.2.1.2.
  https://www.eex.com/fileadmin/EEX/Downloads/Rules/Contract_Specifications/20261120_EEX_Contract_Spezifications_0106a_E_FINAL.pdf
- `OMIP_IBERIA`: base is 00:00 to 24:00 every day, and peak is 08:00 to 20:00 from Monday to Friday. Both are in
  Central European time, which is Spanish time, for the Portuguese futures too. These are OMIP's futures for Spain
  (SPEL) and Portugal (PTEL), and OMIP settles them on the day-ahead prices of OMIE, the Iberian power exchange.
  Source: OMIP Technical Specifications of the MIBEL SPEL Peak Load Financial Futures, 19 April 2021, and of the Base
  Load ones, 12 July 2022, "Delivery Period"; OMIP Notice 06/2006, 1 October 2025, paragraphs 3 to 7.
  https://www.omip.pt/system/files/2026-10/technical-specifications.zip
  https://www.omip.pt/system/files/2025-09/notices-power-gas-en_0.zip
- `ICE_BRITAIN`: base is 23:00 the evening before to 23:00 every day, and peak is 07:00 to 19:00 from Monday to Friday,
  in UK time. These are the UK Base and Peak Electricity Futures (Gregorian), whose months are calendar months.
  Source: ICE Futures Europe, Contract Rules, Section W, "Delivery Day" and "Month Contract".
  https://www.ice.com/publicdocs/contractregs/33_SECTION_W.pdf

EEX's two documents differ. The Contract Specifications say "local time", which would start a Romanian or a Finnish day
an hour earlier. The Benchmark Statements say Central European time for every country in Europe. Its power futures are
settled in cash, at the price that the second one describes, so that is the one used here. `CHECKS.md` compares both
with the prices EEX published.

Public holidays make no difference: every exchange here says Monday to Friday. Other contracts in the same country can
differ, and Spain is an example. EEX's Spanish peak is every day of the week, and OMIP's is Monday to Friday:

>>> EEX_EUROPE.mon_sun_peak(month(2027, 3)).hours - OMIP_IBERIA.peak(month(2027, 3)).hours  # eight weekend days
96

OMIP's hours are EEX's while Spain and Germany change their clocks together, as they have since 1980. Portugal's clock
is an hour behind, so OMIP's Portuguese day starts at 23:00 the evening before, Portuguese time.

This works out hours. It is not a list of what an exchange sells: it will give you a German winter, for example, and EEX
lists no such future. `peak` always means Monday to Friday. EEX's Spanish peak is every day of the week, and it also
sells a German peak weekend. For those, use `mon_sun_peak`:

>>> EEX_EUROPE.peak(month(2027, 3)).hours
276
>>> EEX_EUROPE.mon_sun_peak(month(2027, 3)).hours  # the Spanish Mon-Sun Peak Future
372
>>> EEX_EUROPE.mon_sun_peak(weekend(2027, 1)).hours  # the German Peak Weekend Future
24

Both countries have changed their clocks at the same moment since 1996. While they do, midnight in Berlin is 23:00 in
London, so these two cover exactly the same hours. The British settlement day, in `commodities.power.gb`, is another
thing: it starts at midnight, so a British contract starts in the day before.

The days are plain dates. `month`, `quarter` and the others list them, and you can pass dates of your own.

>>> march = month(2027, 3)
>>> EEX_EUROPE.base(march).hours  # the clocks go forward, so not 744
743
>>> EEX_EUROPE.peak(march).mwh(10)
2760
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from commodities._checks import require_int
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
    require_from_1,
    summer,
    week,
    weekend,
    winter,
    year,
)

__all__ = [
    "EEX_EUROPE",
    "EEX_GERMANY",
    "ICE_BRITAIN",
    "OMIP_IBERIA",
    "Convention",
    "Delivery",
    "Interval",
    "days",
    "efa_block",
    "month",
    "quarter",
    "summer",
    "week",
    "weekend",
    "winter",
    "year",
]


@dataclass(frozen=True, slots=True)
class Convention:
    """How one exchange counts the hours. `EEX_EUROPE`, `OMIP_IBERIA` and `ICE_BRITAIN` are the ones we have checked.

    - `day_starts`: the hour a delivery day starts: 0, or from 12 to 23 on the day before the one it is named after.
    - `peak_hours`: when peak starts and ends, from Monday to Friday. Both must be inside one delivery day.

    Raises ValueError for any other hours. Raises TypeError for an hour that is not an int, or a timezone that is not a
    ZoneInfo.
    """

    name: str
    timezone: ZoneInfo
    day_starts: int
    peak_hours: tuple[int, int]

    def __post_init__(self) -> None:
        if not isinstance(self.timezone, ZoneInfo):
            raise TypeError(f"timezone must be a ZoneInfo, not {type(self.timezone).__name__}")
        require_int(self.day_starts, "day_starts")
        if self.day_starts != 0 and not 12 <= self.day_starts <= 23:  # noqa: PLR2004
            raise ValueError(f"day_starts must be 0, or from 12 to 23, not {self.day_starts}")
        self.block((), *self.peak_hours)  # refuses hours that are not inside the day

    def base(self, on: Iterable[dt.date]) -> Delivery:
        """Every hour of these delivery days.

        Raises ValueError for a day given twice. Raises TypeError for anything that is not a date.

        >>> ICE_BRITAIN.base(month(2027, 1)).start.isoformat()
        '2026-12-31T23:00:00+00:00'
        """
        return self.block(on, self.day_starts, self.day_starts)

    def peak(self, on: Iterable[dt.date]) -> Delivery:
        """The weekday peak: the peak hours of every Monday to Friday in these days, public holidays included.

        Saturdays and Sundays have none. EEX's Spanish peak does have them: use `mon_sun_peak`.

        Raises ValueError for a day given twice. Raises TypeError for anything that is not a date.
        """
        return self.mon_sun_peak(day for day in in_order(on) if day.weekday() < 5)  # noqa: PLR2004

    def mon_sun_peak(self, on: Iterable[dt.date]) -> Delivery:
        """The peak hours of every one of these days, Saturdays and Sundays included.

        Raises ValueError for a day given twice. Raises TypeError for anything that is not a date.
        """
        return self.block(on, *self.peak_hours)

    def offpeak(self, on: Iterable[dt.date]) -> Delivery:
        """What is left of base without peak: nights and weekends.

        Some people say off-peak and mean only the nights. For those, use `block`.

        Raises ValueError for a day given twice. Raises TypeError for anything that is not a date.

        >>> EEX_GERMANY.offpeak(month(2027, 3)).hours
        467
        """
        on = in_order(on)
        ends = sorted(time for shape in (self.base(on), self.peak(on)) for piece in shape.intervals for time in piece)
        # Peak is inside base. So in order of time, what is left is the first piece and then every second one.
        return from_pieces(zip(ends[::2], ends[1::2], strict=True))

    def block(self, on: Iterable[dt.date], start: int, end: int) -> Delivery:
        """The same hours of each of these delivery days, by the local clock. An end of 24 is midnight.

        The block must be inside the delivery day, so a British one can start at 23 and end at 3. If `start` and `end`
        are the same, it is the whole day, and must start when the day does. An hour that the clocks show twice counts
        twice, and one they skip doesn't count.

        Raises ValueError for hours that are not inside the delivery day, or a day given twice. Raises TypeError for
        anything that is not a date, or an hour that is not an int.

        >>> EEX_GERMANY.block(weekend(2027, 1), 12, 16).hours  # the solar hours of one weekend
        8
        """
        for name, hour, latest in (("start", start, 23), ("end", end, 24)):
            require_int(hour, name)
            if not 0 <= hour <= latest:
                raise ValueError(f"{name} must be an hour from 0 to {latest}, not {hour}")
        # Hours since the delivery day started.
        first, last = (start - self.day_starts) % 24, (end - self.day_starts) % 24 or 24
        if first >= last:
            raise ValueError(f"{start} to {end} is not inside a delivery day, which starts at {self.day_starts}")
        return from_pieces((self._at(day, first), self._at(day, last)) for day in in_order(on))

    def _at(self, day: dt.date, hours: int) -> dt.datetime:
        """When the clocks have moved on this many hours since the delivery day started."""
        later, hour = divmod(self.day_starts + hours, 24)
        evening_before = 1 if self.day_starts else 0
        return clock_time(day + (later - evening_before) * DAY, hour, self.timezone)


EEX_EUROPE = Convention("EEX Power Futures", ZoneInfo("Europe/Berlin"), day_starts=0, peak_hours=(8, 20))
"""Power on EEX, for any country in Europe. All of them follow the German clock."""

EEX_GERMANY = EEX_EUROPE
"""The same hours, under the name they had first."""

ICE_BRITAIN = Convention(
    "ICE UK Electricity Futures (Gregorian)", ZoneInfo("Europe/London"), day_starts=23, peak_hours=(7, 19)
)
"""British power on ICE, by calendar month."""

OMIP_IBERIA = Convention("OMIP MIBEL Power Futures", ZoneInfo("Europe/Madrid"), day_starts=0, peak_hours=(8, 20))
"""Spanish and Portuguese power on OMIP. Both follow the Spanish clock."""


def efa_block(on: Iterable[dt.date], number: int) -> Delivery:
    """One of the six four-hour blocks of the British day, as ICE counts the days.

    Block 1 is 23:00 the evening before to 03:00, and block 6 is 19:00 to 23:00. EFA stands for Electricity Forward
    Agreement. NESO, the grid operator, buys reserve by these blocks.

    Raises ValueError for a number that is not 1 to 6, or a day given twice. Raises TypeError for anything that is not a
    date, or a number that is not an int.

    >>> efa_block([dt.date(2027, 3, 28)], 1).hours  # the clocks go forward at 01:00
    3
    """
    require_from_1(number, 6, "EFA block")
    start = ICE_BRITAIN.day_starts + 4 * (number - 1)
    return ICE_BRITAIN.block(on, start % 24, (start + 4) % 24)

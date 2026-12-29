"""Slow, plain workings of the library's answers, to test it against.

Each one is worked out a second way, from the published definition, with nothing from the library but the inputs: no
period alignment, no adding up, no clock or number helper of its own. If both used the same helper, they could agree
because they share a mistake. So these go through time a minute at a time, read the local clock from `zoneinfo`, and
count in exact fractions. They are slow on purpose: keep them simple, and never make them faster.

`Invalid` means the inputs break a rule of the source, so there is no answer. The library must then refuse them too.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal
from fractions import Fraction
from zoneinfo import ZoneInfo

ONE_MINUTE = dt.timedelta(minutes=1)
ONE_DAY = dt.timedelta(days=1)
LENGTHS = (15, 30, 60)

Minutes = frozenset[dt.datetime]  # every minute of a delivery, by when it starts, in UTC
Series = Sequence[tuple[dt.datetime, float | Decimal]]


class Invalid(Exception):  # noqa: N818 (it is not an error in the tests: it is an answer)
    """The inputs break a rule of the source, so there is no answer."""


# The hours of a contract.


@dataclass(frozen=True)
class Exchange:
    """How an exchange's contract specification states its hours: on its local clock.

    - `timezone`: the clock the hours are read on.
    - `day_starts`: the hour of that clock at which a delivery day starts, on the evening before if it isn't 0.
    - `peak`: from what hour to what hour peak runs, Monday to Friday.
    """

    timezone: str
    day_starts: int
    peak: tuple[int, int]


# EEX Benchmark Statements 20a, section 3: 00:00 to 24:00, peak 08:00 to 20:00 Monday to Friday, German time.
EEX = Exchange("Europe/Berlin", 0, (8, 20))
# ICE Futures Europe, Contract Rules, Section W: 23:00 the evening before to 23:00, peak 07:00 to 19:00, UK time.
ICE = Exchange("Europe/London", 23, (7, 19))
# OMIP specifications of 19/04/2021 and 12/07/2022: 00:00 to 24:00, peak 08:00 to 20:00 Monday to Friday, Spanish time.
OMIP = Exchange("Europe/Madrid", 0, (8, 20))


def delivery_day(exchange: Exchange, local: dt.datetime) -> dt.date:
    """The delivery day that a time on the exchange's clock belongs to."""
    if exchange.day_starts == 0:
        return local.date()
    # A day that starts at 23:00 the evening before: move the clock on an hour, and read the date.
    return (local.replace(tzinfo=None) + dt.timedelta(hours=24 - exchange.day_starts)).date()


def block(exchange: Exchange, days: Sequence[dt.date], start: int, end: int, *, weekdays: bool = False) -> Minutes:
    """Every minute, in UTC, whose clock time is from `start` to `end` in one of these delivery days.

    An end of 24 is midnight. The same start and end is the whole day, and then it must be when the day starts. With
    `weekdays`, only Monday to Friday. An hour the clock shows twice is in it twice, and one it skips is not in it.
    """
    if len(set(days)) != len(days):
        raise Invalid("a day given twice would be delivered twice")
    # How far into the delivery day, in hours of the clock, the block starts and ends.
    first = (start - exchange.day_starts) % 24
    last = (end - exchange.day_starts) % 24
    if start == end:
        if start != exchange.day_starts:
            raise Invalid("a whole day must start when the delivery day starts")
        first, last = 0, 24
    elif last == 0:
        last = 24
    if first >= last:
        raise Invalid("the block is not inside a delivery day")
    if not days:
        return frozenset()
    clock = ZoneInfo(exchange.timezone)
    wanted = set(days)
    found = set()
    minute = dt.datetime.combine(min(days) - 2 * ONE_DAY, dt.time(), dt.UTC)
    until = dt.datetime.combine(max(days) + 2 * ONE_DAY, dt.time(), dt.UTC)
    while minute < until:
        local = minute.astimezone(clock)
        day = delivery_day(exchange, local)
        into = (local.hour - exchange.day_starts) % 24
        if day in wanted and (not weekdays or day.weekday() < 5) and first <= into < last:
            found.add(minute)
        minute += ONE_MINUTE
    return frozenset(found)


def shape(exchange: Exchange, name: str, days: Sequence[dt.date]) -> Minutes:
    """Base, peak, Monday-to-Sunday peak or off-peak, as each exchange's specification defines it."""
    base = block(exchange, days, exchange.day_starts, exchange.day_starts)
    if name == "base":
        return base
    if name == "mon_sun_peak":
        return block(exchange, days, *exchange.peak)
    peak = block(exchange, days, *exchange.peak, weekdays=True)
    if name == "peak":
        return peak
    return base - peak  # off-peak: what is left of base without peak


def minutes_of(intervals: Iterable[tuple[dt.datetime, dt.datetime]]) -> Minutes:
    """Every minute of some stretches of time, in UTC."""
    found = set()
    for start, end in intervals:
        minute = start.astimezone(dt.UTC)
        while minute < end:
            found.add(minute)
            minute += ONE_MINUTE
    return frozenset(found)


# Gas days.


def summer_time(day: dt.date) -> bool:
    """Whether the clocks show summer time at 05:00 UTC on this date.

    From the last Sunday of March to the last Sunday of October (Directive 2000/84/EC, articles 2 and 3). The change
    comes at 01:00 UTC. Worked out from the calendar alone, with no list of timezones.
    """

    def last_sunday(month: int) -> dt.date:
        return next(
            day
            for day in (dt.date(on.year, month, 31 - back) for on in [day] for back in range(7))
            if day.isoweekday() == 7
        )

    return last_sunday(3) <= day < last_sunday(10)


def gas_days(days: Sequence[dt.date], first_day: dt.date) -> Minutes:
    """Every minute of these gas days, in the words of Regulation (EU) 2017/459, Article 3(16).

    "the period from 5:00 to 5:00 UTC the following day for winter time and from 4:00 to 4:00 UTC the following day when
    daylight saving is applied". Britain's 05:00 is the same instant, because its clock is an hour behind.
    """
    if len(set(days)) != len(days):
        raise Invalid("a day given twice would be delivered twice")
    if any(day < first_day for day in days):
        raise Invalid("a gas day before the rule")

    def starts(day: dt.date) -> dt.datetime:
        return dt.datetime.combine(day, dt.time(4 if summer_time(day) else 5), dt.UTC)

    return minutes_of((starts(day), starts(day + ONE_DAY)) for day in days)


# Units of gas, from the joules in the Units of Measurement Regulations 1995: a British thermal unit is
# 1.05505585257348 kJ and a therm 105.505585257348 MJ.

JOULES_PER_MMBTU = Fraction("1.05505585257348") * 1000 * 10**6
JOULES_PER_THERM = Fraction("105.505585257348") * 10**6
JOULES_PER_MWH = Fraction(3600) * 10**6


def gas_amount(amount: Fraction, unit: Fraction, other: Fraction) -> Fraction:
    """An amount in one unit of energy, in another. Each unit is given in joules."""
    return amount * unit / other


def gas_price(price: Fraction, per: Fraction, other: Fraction) -> Fraction:
    """A price for one unit of energy, as the price of another. A bigger unit costs more."""
    return price * other / per


# Numbers.


def fraction(value: object, *, decimal_only: bool = False) -> Fraction:
    """A price or a volume, exactly. Only a finite float or Decimal is a number here: not a bool, an int or text."""
    kinds: tuple[type, ...] = (Decimal,) if decimal_only else (float, Decimal)
    if type(value) not in kinds:
        raise Invalid(f"{value!r} is not a {' or '.join(kind.__name__ for kind in kinds)}")
    assert isinstance(value, (float, Decimal))
    if not (value.is_finite() if isinstance(value, Decimal) else math.isfinite(value)):
        raise Invalid(f"{value!r} is not finite")
    return Fraction(value)


def rounded(value: Fraction, *, decimals: bool) -> float | Decimal:
    """How the library promises to round: to 28 significant digits, a half to the even one; or to the nearest float."""
    if not decimals:
        return value.numerator / value.denominator
    return Context(prec=28, rounding=ROUND_HALF_EVEN).divide(Decimal(value.numerator), Decimal(value.denominator))


def one_kind(*series: Series) -> bool:
    """Whether the values are Decimals. Floats and Decimals together mean nothing safe, so they are refused."""
    kinds = {type(value) for values in series for _, value in values}
    if kinds == {Decimal}:
        return True
    if kinds <= {float}:
        return False
    raise Invalid("floats and Decimals mixed")


# Prices over a delivery.


def by_minute(
    delivery: Minutes, values: Series, length: int, *, decimal_only: bool = False
) -> dict[dt.datetime, Fraction]:
    """The value of each minute of the delivery: that of the one observation that covers it.

    Each observation lasts `length` minutes from when it starts. One wholly outside the delivery is left out. One
    partly in it is refused, because it isn't clear what it is a price of. So is a minute with no value, or two.
    """
    if length not in LENGTHS:
        raise Invalid(f"{length} minutes is not a period")
    if not delivery:
        raise Invalid("a delivery with no hours")
    seen: set[dt.datetime] = set()
    found: dict[dt.datetime, Fraction] = {}
    for start, value in values:
        instant = _instant(start)
        if instant in seen:
            raise Invalid(f"two values at {instant}")
        seen.add(instant)
        exact = fraction(value, decimal_only=decimal_only)
        for minute in _covers(delivery, instant, length):
            if minute in found:
                raise Invalid(f"two values cover {minute}")
            found[minute] = exact
    if missing := delivery - found.keys():
        raise Invalid(f"no value for {min(missing)}")
    return found


def _instant(start: dt.datetime) -> dt.datetime:
    if start.tzinfo is None:
        raise Invalid("a time with no timezone")
    return start.astimezone(dt.UTC)


def _covers(delivery: Minutes, instant: dt.datetime, length: int) -> list[dt.datetime]:
    """The minutes of the delivery that a value from this instant covers: all of its own, or none."""
    span = [instant + n * ONE_MINUTE for n in range(length)]
    inside = [minute for minute in span if minute in delivery]
    if inside and len(inside) != length:
        raise Invalid(f"the value at {instant} is only partly inside the delivery")
    return inside


def average_price(delivery: Minutes, prices: Series, minutes: int) -> Fraction:
    """Delivering the same power throughout, every minute counts the same (EEX Benchmark Statements 20a, section 3)."""
    priced = by_minute(delivery, prices, minutes)
    return sum(priced.values(), Fraction(0)) / len(priced)


def weighted(
    delivery: Minutes, prices: Series, volumes: Series, minutes: int, volume_minutes: int | None
) -> tuple[Fraction, Fraction]:
    """The volume-weighted price, and the plain average of the same prices.

    Each volume is spread evenly over its minutes, and each minute's energy is worth that minute's price. That is EEG
    2023, Anlage 1, 3.3.2 for the market value of solar, which weights each hour's price by that hour's generation.
    """
    if volume_minutes is None:
        volume_minutes = minutes
    if volume_minutes > minutes:
        raise Invalid("a volume can't be shared among several prices without a guess")
    priced = by_minute(delivery, prices, minutes)
    measured = by_minute(delivery, volumes, volume_minutes)
    if any(volume < 0 for volume in measured.values()):
        raise Invalid("a volume below zero")
    total = sum(measured.values(), Fraction(0)) / volume_minutes
    if total == 0:
        raise Invalid("no volume, so no price")
    value = sum((priced[minute] * measured[minute] for minute in delivery), Fraction(0)) / volume_minutes
    return value / total, sum(priced.values(), Fraction(0)) / len(priced)


def capture_rate(
    delivery: Minutes, prices: Series, generation: Series, minutes: int, generation_minutes: int | None
) -> Fraction:
    """The capture price as a share of the plain average. Below zero or zero, a share means nothing."""
    capture, average = weighted(delivery, prices, generation, minutes, generation_minutes)
    if average <= 0:
        raise Invalid("a share of an average that isn't above zero")
    return capture / average


def implied_price(target: Minutes, known: Sequence[tuple[Minutes, Fraction]]) -> Fraction:
    """The price at which the parts are worth the whole: 1 MW in every minute, at its price.

    Either the known deliveries make up the target exactly, or one of them is a whole that the target and the others
    make up exactly. Anything else is refused.
    """
    if not target or any(not minutes for minutes, _ in known):
        raise Invalid("a delivery with no hours")

    def make_up(parts: Sequence[Minutes], whole: Minutes) -> bool:
        return sum(map(len, parts)) == len(whole) and frozenset().union(*parts) == whole

    def worth(parts: Iterable[tuple[Minutes, Fraction]]) -> Fraction:
        return sum((len(minutes) * price for minutes, price in parts), Fraction(0))

    answers = set()
    if make_up([minutes for minutes, _ in known], target):
        answers.add(worth(known) / len(target))
    for n, (whole, price) in enumerate(known):
        others = [*known[:n], *known[n + 1 :]]
        if make_up([target, *(minutes for minutes, _ in others)], whole):
            answers.add((len(whole) * price - worth(others)) / len(target))
    if not answers:
        raise Invalid("the deliveries don't fit")
    (answer,) = answers  # two ways to fit that give two prices would be a mistake here
    return answer


# Settlement.


@dataclass(frozen=True)
class Settled:
    """Exact amounts, before any rounding."""

    total: Fraction
    periods: tuple[tuple[dt.datetime, Fraction], ...]


def fixed_for_floating(
    delivery: Minutes, prices: Series, volumes: Series, strike: Decimal | Series, minutes: int
) -> Settled:
    """In each period, the volume times the strike less the market price: what the fixed side pays.

    Each period's volume is spread evenly over its minutes, and each minute is paid at that minute's strike less its
    price. A period is one volume. Only Decimals, so that money is never a float.
    """
    priced = by_minute(delivery, prices, minutes, decimal_only=True)
    measured = by_minute(delivery, volumes, minutes, decimal_only=True)
    if isinstance(strike, Decimal):
        agreed = dict.fromkeys(delivery, fraction(strike, decimal_only=True))
    else:
        agreed = by_minute(delivery, strike, minutes, decimal_only=True)
    if any(volume < 0 for volume in measured.values()):
        raise Invalid("a volume below zero would turn the payment round without saying so")
    periods = []
    for start, _ in sorted(volumes, key=lambda pair: pair[0].astimezone(dt.UTC)):
        instant = start.astimezone(dt.UTC)
        if instant not in delivery:
            continue
        span = [instant + n * ONE_MINUTE for n in range(minutes)]
        amount = sum((measured[m] / minutes * (agreed[m] - priced[m]) for m in span), Fraction(0))
        periods.append((instant, amount))
    return Settled(sum((amount for _, amount in periods), Fraction(0)), tuple(periods))


# Business days.


class BusinessDays:
    """A calendar walked one day at a time: a business day is a weekday that is not one of its holidays.

    The holidays are the calendar's own lists, read with `holidays(year)` for every year it covers: they are data,
    checked against the official lists elsewhere. Together, two calendars have each other's holidays, in the years both
    cover. A day in a year that isn't covered has no answer.
    """

    def __init__(self, *calendars: object) -> None:
        """One calendar, or several together."""
        self.first = max(calendar.first for calendar in calendars)  # type: ignore[attr-defined]
        self.last = min(calendar.last for calendar in calendars)  # type: ignore[attr-defined]
        if self.last < self.first:
            raise Invalid("no year in common")
        self.holidays = {
            day
            for calendar in calendars
            for year in range(self.first, self.last + 1)
            for day in calendar.holidays(year)  # type: ignore[attr-defined]
        }

    def is_business_day(self, day: dt.date) -> bool:
        """A weekday that is not a holiday."""
        if not self.first <= day.year <= self.last:
            raise Invalid(f"{day.year} is not covered")
        return day.weekday() < 5 and day not in self.holidays

    def add_business_days(self, day: dt.date, business_days: int) -> dt.date:
        """Walk forwards, or back if below zero, until that many business days have passed. The day itself never counts.

        Zero could mean the day itself or the next business day, so it has no answer.
        """
        if business_days == 0:
            raise Invalid("zero business days")
        self.is_business_day(day)  # only for its year
        step = ONE_DAY if business_days > 0 else -ONE_DAY
        passed = 0
        while passed < abs(business_days):
            day += step
            if self.is_business_day(day):
                passed += 1
        return day

    def count_business_days(self, start: dt.date, end: dt.date) -> int:
        """The business days after `start`, up to and including `end`."""
        if end < start:
            raise Invalid("an end before the start")
        self.is_business_day(start)  # only for its year
        self.is_business_day(end)
        return sum(self.is_business_day(start + n * ONE_DAY) for n in range(1, (end - start).days + 1))

    def adjust(self, day: dt.date, convention: str) -> dt.date:
        """The day moved to a business day, by name: as far as it must go, and no further.

        Following is the first business day from `day` on, and preceding the last one up to it. The modified ones take
        the other way if the first would leave the month. Unadjusted is the day itself.
        """
        conventions: dict[str, Callable[[dt.date], dt.date]] = {
            "unadjusted": self._unadjusted,
            "following": self._following,
            "preceding": self._preceding,
            "modified following": lambda d: self._modified(d, self._following, self._preceding),
            "modified preceding": lambda d: self._modified(d, self._preceding, self._following),
        }
        if convention not in conventions:
            raise Invalid(f"no convention called {convention!r}")
        return conventions[convention](day)

    def _unadjusted(self, day: dt.date) -> dt.date:
        self.is_business_day(day)  # only for its year
        return day

    def _following(self, day: dt.date) -> dt.date:
        while not self.is_business_day(day):
            day += ONE_DAY
        return day

    def _preceding(self, day: dt.date) -> dt.date:
        while not self.is_business_day(day):
            day -= ONE_DAY
        return day

    @staticmethod
    def _modified(
        day: dt.date, first: Callable[[dt.date], dt.date], otherwise: Callable[[dt.date], dt.date]
    ) -> dt.date:
        moved = first(day)
        return moved if moved.month == day.month else otherwise(day)

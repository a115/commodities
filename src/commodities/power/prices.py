"""The average price over a contract's hours, and the price of one delivery that others add up to.

Both are arithmetic on prices you bring. They don't say what a contract trades at: a quoted quarter can differ from the
average of its months, because of the gap between buyers' and sellers' prices, and when each one was quoted.

A contract delivers the same power in every hour, so each hour counts the same. This is not the average price of what a
wind farm or a battery sold, which depends on how much it sold in each hour.

Prices can be floats, as they are in a pandas column, or Decimals. Give floats and the answer is a float, give Decimals
and it is a Decimal. Either way it is worked out exactly, and rounded once at the end.

You choose prices that belong together: one currency, one unit, one market and one moment. German and British contracts
can cover exactly the same hours, so nothing here can tell that you have mixed them.

>>> from commodities.power.delivery import EEX_EUROPE, month
>>> march = month(2027, 3)
>>> base, peak = EEX_EUROPE.base(march), EEX_EUROPE.peak(march)
>>> round(implied_price(EEX_EUROPE.offpeak(march), [(base, Decimal(80)), (peak, Decimal(95))]), 2)
Decimal('71.13')
"""

from __future__ import annotations

import datetime as dt
from bisect import bisect_left
from collections.abc import Iterable
from decimal import Decimal
from fractions import Fraction
from itertools import chain
from typing import overload

from commodities._checks import require_aware, require_once, require_one_kind
from commodities._numbers import exact, exact_sum, to_decimal
from commodities.power.delivery import Delivery

__all__ = ["average_price", "implied_price"]


@overload
def average_price(delivery: Delivery, prices: Iterable[tuple[dt.datetime, Decimal]], *, minutes: int) -> Decimal: ...
@overload
def average_price(delivery: Delivery, prices: Iterable[tuple[dt.datetime, float]], *, minutes: int) -> float: ...
def average_price(
    delivery: Delivery, prices: Iterable[tuple[dt.datetime, float | Decimal]], *, minutes: int
) -> float | Decimal:
    """The average price of delivering the same power throughout.

    - `prices`: when each period starts, and its price. In any order. For a dictionary, pass its `items()`,
      and key it by UTC: Python keeps only one of the two local hours when the clocks go back. For a pandas column,
      pass its `items()` too, with a timezone on its index.
    - `minutes`: how long each price lasts: 15, 30 or 60. Only you know this: it checks that the times fit.

    Prices wholly outside the delivery are ignored, so you can pass a whole month and ask for its peak. Below zero is a
    price like any other, and so is zero. A Decimal answer is rounded to 28 significant digits, a half to the even
    digit, and a float one to the nearest float.

    If the prices change between hours and quarter hours part of the way through, average each part, then use
    `implied_price` to put them together. Give each part only its own prices: every price you pass is taken to last
    `minutes`, so the last quarter hours before an hourly part would seem to run into it, and be refused.

    Raises ValueError if a period has no price, or two; if a price runs into the delivery without starting with one of
    its periods, as quarter hours do when `minutes` is 60; if there are no hours, such as peak at a weekend; or for a
    time that has no timezone, or that the clocks skipped. Also for a price that is NaN, as pandas marks a missing
    one, or infinite. Raises TypeError for a price that is not a number, as pandas.NA is not, or for floats mixed
    with Decimals.

    >>> from commodities.power.delivery import EEX_EUROPE
    >>> morning = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 10)
    >>> eight = dt.datetime(2027, 1, 4, 7, tzinfo=dt.UTC)  # 08:00 in Germany
    >>> average_price(morning, [(eight, Decimal(90)), (eight + dt.timedelta(hours=1), Decimal(70))], minutes=60)
    Decimal('80')
    """
    periods = [period.start for period in delivery.split(minutes)]
    _require_hours(delivery, "delivery")
    given = [(require_aware(start, "start"), price) for start, price in prices]
    decimals = require_one_kind((price for _, price in given), "price")
    require_once((start for start, _ in given), "start")  # in UTC, where an hour that the clocks repeat is two
    length = dt.timedelta(minutes=minutes)
    inside = {start: price for start, price in given if _overlaps(delivery, start, start + length)}
    if missing := [start for start in periods if start not in inside]:
        raise ValueError(f"{len(missing)} of {len(periods)} periods have no price, the first at {missing[0]}")
    if len(inside) > len(periods):
        astray = min(inside.keys() - set(periods))
        raise ValueError(f"the price at {astray} must start with a period of {minutes} minutes")
    return _rounded(exact_sum(inside.values()) / len(periods), decimals=decimals)


@overload
def implied_price(target: Delivery, known: Iterable[tuple[Delivery, Decimal]]) -> Decimal: ...
@overload
def implied_price(target: Delivery, known: Iterable[tuple[Delivery, float]]) -> float: ...
def implied_price(target: Delivery, known: Iterable[tuple[Delivery, float | Decimal]]) -> float | Decimal:
    """The price that makes the parts of a delivery worth the same as the whole.

    `known` is other deliveries and their prices. Either they add up to the target, as three months do to a quarter. Or
    one of them is the whole, and the target is what is left without the others, as off-peak is base without peak.

    The hours themselves must fit, not only how many there are. These are the only two ways they can fit: it doesn't
    solve for a price that needs a longer chain of steps.

    Everything is exact until the last division, which rounds as `average_price` does. But the prices you give may be
    rounded, and that matters when a small part comes from a large whole. Work out one hour from a year and the rest of
    it, and a cent on the year's price moves the answer by 87.60.

    Raises ValueError if the deliveries overlap, leave a gap or don't fit the target, or if one has no hours. Also
    for a price that is NaN or infinite. Raises TypeError for a price that is not a number, or for floats mixed with
    Decimals.

    >>> from commodities.power.delivery import ICE_BRITAIN, month, quarter
    >>> months = [(ICE_BRITAIN.base(month(2027, n)), Decimal(price)) for n, price in ((4, 70), (5, 64), (6, 61))]
    >>> round(implied_price(ICE_BRITAIN.base(quarter(2027, 2)), months), 2)
    Decimal('64.99')
    """
    known = list(known)
    _require_hours(target, "target")
    for delivery, _ in known:
        _require_hours(delivery, "known delivery")
    decimals = require_one_kind((price for _, price in known), "price")
    if _together(delivery for delivery, _ in known) == target:
        return _rounded(sum(map(_value, known), Fraction(0)) / target.hours, decimals=decimals)
    for n, whole in enumerate(known):
        others = known[:n] + known[n + 1 :]
        if _together([target, *(delivery for delivery, _ in others)]) == whole[0]:
            left = _value(whole) - sum(map(_value, others), Fraction(0))
            return _rounded(left / target.hours, decimals=decimals)
    raise ValueError(
        "the known deliveries must add up to the target, or one must be the target and the others together"
    )


def _rounded(price: Fraction, *, decimals: bool) -> float | Decimal:
    return to_decimal(price) if decimals else float(price)


def _value(priced: tuple[Delivery, float | Decimal]) -> Fraction:
    """What 1 MW throughout costs."""
    delivery, price = priced
    return delivery.hours * Fraction(*exact(price))


def _together(parts: Iterable[Delivery]) -> Delivery | None:
    """All these hours as one delivery, or None if any two overlap."""
    try:
        return Delivery(tuple(sorted(chain.from_iterable(part.intervals for part in parts))))
    except ValueError:
        return None


def _overlaps(delivery: Delivery, start: dt.datetime, end: dt.datetime) -> bool:
    before = bisect_left(delivery.intervals, end, key=lambda interval: interval.start)
    return before > 0 and start < delivery.intervals[before - 1].end


def _require_hours(delivery: Delivery, name: str) -> None:
    if not delivery.intervals:
        raise ValueError(f"the {name} must have at least one hour")

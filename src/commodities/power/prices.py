"""The average price over a contract's hours, and the price of one delivery that others add up to.

Both are arithmetic on prices you bring. They don't say what a contract trades at: a quoted quarter can differ from the
average of its months, because of the gap between buyers' and sellers' prices, and when each one was quoted.

A contract delivers the same power in every hour, so each hour counts the same. The price of what a wind farm or a
battery sold depends on how much it sold in each hour: that is `volume_weighted_price`, and for a wind or solar farm's
own output, `capture_price` and `capture_rate`.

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
from bisect import bisect_right
from collections.abc import Iterable
from decimal import Decimal
from fractions import Fraction
from itertools import chain
from typing import overload

from commodities._checks import require_number, require_one_kind
from commodities._numbers import exact, exact_sum, to_decimal
from commodities.power._periods import in_periods, require_hours
from commodities.power.delivery import Delivery

__all__ = ["average_price", "capture_price", "capture_rate", "implied_price", "volume_weighted_price"]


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
    given = list(prices)
    decimals = require_one_kind((price for _, price in given), "price")
    periods, inside = in_periods(delivery, given, minutes, "price")
    return _rounded(exact_sum(inside.values()) / len(periods), decimals=decimals)


@overload
def volume_weighted_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, Decimal]],
    volumes: Iterable[tuple[dt.datetime, Decimal]],
    *,
    minutes: int,
    volume_minutes: int | None = None,
) -> Decimal: ...
@overload
def volume_weighted_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float]],
    volumes: Iterable[tuple[dt.datetime, float]],
    *,
    minutes: int,
    volume_minutes: int | None = None,
) -> float: ...
def volume_weighted_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float | Decimal]],
    volumes: Iterable[tuple[dt.datetime, float | Decimal]],
    *,
    minutes: int,
    volume_minutes: int | None = None,
) -> float | Decimal:
    """The average price of what was bought or sold: each period's price counts as much as its volume.

    - `prices` and `volumes`: when each period starts, and its price or its volume in MWh. Give them as for
      `average_price`. Every period of the delivery needs both.
    - `minutes`: how long each price lasts, 15, 30 or 60. `volume_minutes`: how long each volume lasts, if not the
      same. A volume can last a part of a price's period, as a quarter hour is of an hour, never longer: an hour's
      volume can't be shared among four prices without a guess.

    The sum of each volume times its price, divided by the sum of the volumes. A volume of zero counts for nothing.
    Below zero is refused: a sale and a purchase would cancel out, and the answer would mean nothing. So is a total of
    zero, which has no price. Rounded as `average_price` is.

    Raises ValueError and TypeError as `average_price` does, for the volumes too. Also ValueError if a volume lasts
    longer than a price, if one is below zero, or if they add up to zero.

    >>> from commodities.power.delivery import EEX_EUROPE
    >>> two_hours = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 10)
    >>> eight = dt.datetime(2027, 1, 4, 7, tzinfo=dt.UTC)  # 08:00 in Germany
    >>> prices = [(eight, Decimal(90)), (eight + dt.timedelta(hours=1), Decimal(70))]
    >>> volumes = [(eight, Decimal(1)), (eight + dt.timedelta(hours=1), Decimal(3))]
    >>> volume_weighted_price(two_hours, prices, volumes, minutes=60)
    Decimal('75')
    """
    weighted = _Weighted(delivery, prices, volumes, minutes, volume_minutes, "volume")
    return _rounded(weighted.value / weighted.total, decimals=weighted.decimals)


@overload
def capture_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, Decimal]],
    generation: Iterable[tuple[dt.datetime, Decimal]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> Decimal: ...
@overload
def capture_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float]],
    generation: Iterable[tuple[dt.datetime, float]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> float: ...
def capture_price(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float | Decimal]],
    generation: Iterable[tuple[dt.datetime, float | Decimal]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> float | Decimal:
    """The average price that a wind or solar farm's output was worth in the market: what it "captured".

    It is `volume_weighted_price`, with what the farm generated in each period as the volume, in MWh. Germany's
    monthly market value for solar is this, with the day-ahead price and the grid operators' estimate of all solar
    generation in Germany. Solar generates most when prices are low, so its capture price is usually below the
    average.

    Raises ValueError and TypeError as `volume_weighted_price` does. If the farm generated nothing, there is no
    capture price: ValueError.

    >>> from commodities.power.delivery import EEX_EUROPE
    >>> noon = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
    >>> eleven = dt.datetime(2027, 6, 7, 9, tzinfo=dt.UTC)  # 11:00 in Germany
    >>> hours = [eleven + dt.timedelta(hours=n) for n in range(3)]
    >>> prices = zip(hours, map(Decimal, (100, 60, -20)), strict=True)
    >>> solar = zip(hours, map(Decimal, (2, 5, 8)), strict=True)
    >>> round(capture_price(noon, prices, solar, minutes=60), 2)
    Decimal('22.67')
    """
    weighted = _Weighted(delivery, prices, generation, minutes, generation_minutes, "generation")
    return _rounded(weighted.value / weighted.total, decimals=weighted.decimals)


@overload
def capture_rate(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, Decimal]],
    generation: Iterable[tuple[dt.datetime, Decimal]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> Decimal: ...
@overload
def capture_rate(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float]],
    generation: Iterable[tuple[dt.datetime, float]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> float: ...
def capture_rate(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, float | Decimal]],
    generation: Iterable[tuple[dt.datetime, float | Decimal]],
    *,
    minutes: int,
    generation_minutes: int | None = None,
) -> float | Decimal:
    """The capture price as a share of the average price over the same periods: 0.5 is half.

    The average is `average_price` of the same prices over the same delivery, so every period counts the same.
    Worked out exactly from the two, and rounded once.

    Raises ValueError and TypeError as `capture_price` does. Also ValueError if the average price is zero or below,
    because then the share means nothing.

    >>> from commodities.power.delivery import EEX_EUROPE
    >>> noon = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
    >>> eleven = dt.datetime(2027, 6, 7, 9, tzinfo=dt.UTC)
    >>> hours = [eleven + dt.timedelta(hours=n) for n in range(3)]
    >>> prices = zip(hours, map(Decimal, (100, 60, -20)), strict=True)
    >>> solar = zip(hours, map(Decimal, (2, 5, 8)), strict=True)
    >>> round(capture_rate(noon, prices, solar, minutes=60), 4)
    Decimal('0.4857')
    """
    weighted = _Weighted(delivery, prices, generation, minutes, generation_minutes, "generation")
    average = exact_sum(weighted.priced.values()) / len(weighted.priced)
    if average <= 0:
        raise ValueError(f"the average price is {float(average):g}, so a share of it means nothing")
    return _rounded(weighted.value / weighted.total / average, decimals=weighted.decimals)


class _Weighted:
    """Each volume times the price of the period it falls in, all added up, and the volumes added up. Exact."""

    def __init__(
        self,
        delivery: Delivery,
        prices: Iterable[tuple[dt.datetime, float | Decimal]],
        volumes: Iterable[tuple[dt.datetime, float | Decimal]],
        minutes: int,
        volume_minutes: int | None,
        name: str,
    ) -> None:
        prices, volumes = list(prices), list(volumes)
        for _, price in prices:
            require_number(price, "price")
        for _, volume in volumes:
            require_number(volume, name)
        self.decimals = require_one_kind(chain((p for _, p in prices), (v for _, v in volumes)), f"price and {name}")
        starts, self.priced = in_periods(delivery, prices, minutes, "price")
        _, measured = in_periods(delivery, volumes, minutes if volume_minutes is None else volume_minutes, name)
        if volume_minutes is not None and volume_minutes > minutes:
            raise ValueError(
                f"each {name} must last as long as a price, or a part of one: not {volume_minutes} minutes"
            )
        if below := sorted(start for start, volume in measured.items() if volume < 0):
            raise ValueError(f"a {name} must not be below zero, as it is at {below[0]}")
        self.total = exact_sum(measured.values())
        if not self.total:
            raise ValueError(f"the {name} adds up to zero, so it has no price")
        self.value = sum(
            (
                Fraction(*exact(volume)) * Fraction(*exact(self.priced[starts[bisect_right(starts, start) - 1]]))
                for start, volume in measured.items()
            ),
            Fraction(0),
        )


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
    require_hours(target, "target")
    for delivery, _ in known:
        require_hours(delivery, "known delivery")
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

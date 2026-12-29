"""What a fixed-for-floating swap pays: the money that changes hands when a fixed price is set against a market price.

A virtual power purchase agreement is settled this way. The generator sells its power in the market at the market price,
and the buyer pays it the difference between the agreed price, the strike, and the market price, on an agreed volume.
Together, the generator gets the strike for that volume. If the market price is above the strike, the generator pays
the difference instead. A contract for difference settles the same way.

For each period: the volume, times the strike less the market price. Then all the periods added up.

This is only the arithmetic. The contract says which volume counts in each period (what was generated, a fixed
baseload, what was metered after losses), which market price, and what happens when it is below zero, or when the
generator was told to stop. Work those out first and pass the result. There are no floors, caps or indexation here.

Amounts are Decimal, in the currency of the prices, and worked out exactly. Each one is rounded once, to 28 significant
digits, as `Decimal` does. The total is the exact sum, rounded on its own, so if amounts ever need more than 28 digits,
the periods can add up to a total that differs in the last one. How to round them to the penny is up to the contract.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from commodities._checks import require_decimal
from commodities._numbers import exact, to_decimal
from commodities.power._periods import in_periods
from commodities.power.delivery import Delivery

__all__ = ["Settlement", "fixed_for_floating"]


@dataclass(frozen=True, slots=True)
class Settlement:
    """What the side that pays the fixed price pays the side that receives it, in total and for each period.

    Above zero, the buyer of a virtual PPA pays the generator. Below zero, the generator pays the buyer.
    """

    total: Decimal
    periods: tuple[tuple[dt.datetime, Decimal], ...]  # when each period starts, in UTC, and its amount, in order


def fixed_for_floating(
    delivery: Delivery,
    prices: Iterable[tuple[dt.datetime, Decimal]],
    volumes: Iterable[tuple[dt.datetime, Decimal]],
    *,
    strike: Decimal | Iterable[tuple[dt.datetime, Decimal]],
    minutes: int,
) -> Settlement:
    """For each period of the delivery, the volume times the strike less the market price; and the total.

    - `prices` and `volumes`: when each period starts, and its market price or its volume in MWh. Give them as for
      `average_price`, all Decimal. Each period of the delivery needs both. Those for other periods are left out.
    - `strike`: the fixed price, the same in every period; or when each period starts, and its strike.
    - `minutes`: how long each period lasts, 15, 30 or 60. Prices, volumes and strikes all last as long.

    The volume can be zero. Below zero is refused: whether it is paid or charged is the sign of the result, and a
    negative volume would turn it around without saying so.

    Raises ValueError if a period has no price, volume or strike, or two; if one starts part of the way through a
    period; or if a volume is below zero. Raises TypeError for a price, volume or strike that is not a Decimal.

    >>> from commodities.power.delivery import EEX_EUROPE
    >>> noon = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
    >>> eleven = dt.datetime(2027, 6, 7, 9, tzinfo=dt.UTC)  # 11:00 in Germany
    >>> hours = [eleven + dt.timedelta(hours=n) for n in range(3)]
    >>> prices = zip(hours, map(Decimal, (100, 60, -20)), strict=True)
    >>> solar = zip(hours, map(Decimal, (2, 5, 8)), strict=True)
    >>> paid = fixed_for_floating(noon, prices, solar, strike=Decimal(50), minutes=60)
    >>> paid.total
    Decimal('410')
    >>> [amount for _, amount in paid.periods]
    [Decimal('-100'), Decimal('-50'), Decimal('560')]
    """
    starts, priced = in_periods(delivery, _decimals(prices, "price"), minutes, "price")
    _, measured = in_periods(delivery, _decimals(volumes, "volume"), minutes, "volume")
    one: object = strike
    if isinstance(one, str):  # Python would take it for a list of letters
        raise TypeError("strike must be a Decimal, not str")
    if isinstance(strike, Iterable):
        _, agreed = in_periods(delivery, _decimals(strike, "strike"), minutes, "strike")
    else:
        require_decimal(strike, "strike")
        agreed = dict.fromkeys(starts, strike)
    if below := [start for start in starts if measured[start] < 0]:
        raise ValueError(f"a volume must not be below zero, as it is at {below[0]}")
    amounts = [_exact(measured[start]) * (_exact(agreed[start]) - _exact(priced[start])) for start in starts]
    return Settlement(
        total=to_decimal(sum(amounts, Fraction(0))),
        periods=tuple((start, to_decimal(amount)) for start, amount in zip(starts, amounts, strict=True)),
    )


def _decimals(values: Iterable[tuple[dt.datetime, Decimal]], name: str) -> list[tuple[dt.datetime, Decimal]]:
    given = list(values)
    for _, value in given:
        require_decimal(value, name)
    return given


def _exact(value: Decimal) -> Fraction:
    return Fraction(*exact(value))

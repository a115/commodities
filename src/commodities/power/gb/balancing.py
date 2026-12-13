"""What the Balancing Mechanism pays a generator, a battery or any other BM Unit, for one settlement period.

Two amounts, from the Balancing and Settlement Code, Section T:

- the cashflow (3.10 and 3.11): each accepted volume, times its price, times the transmission loss multiplier;
- the non-delivery charge (4.8): what is taken back when the meter shows less than was expected.

The net is the cashflow less the charge.

The text of 3.10, 3.11 and 4.8 was read in version 47.0, in force from 29 October 2026. Earlier versions also counted
Replacement Reserve. This library leaves it out, so it does not cover a unit in a period where it had any.

You supply the accepted volumes, prices, expected and metered volumes, and loss multiplier. They are in Elexon's
settlement files.
Amounts are Decimal, in pounds, and not rounded. Volumes are in MWh.

Source: https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from commodities._checks import require_decimal

__all__ = ["AcceptedPair", "NonDelivery", "NonDeliveryLine", "cashflow", "non_delivery"]

ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class AcceptedPair:
    """One bid-offer pair: its two prices, and how much of each was accepted in the period.

    An offer raises output or cuts demand, so its volume is zero or more. A bid does the opposite, so its volume is
    zero or less. Elexon's files use the same signs.
    """

    number: int
    offer_price: Decimal = ZERO
    offer_volume: Decimal = ZERO
    bid_price: Decimal = ZERO
    bid_volume: Decimal = ZERO

    def __post_init__(self) -> None:
        if isinstance(self.number, bool) or not isinstance(self.number, int):
            raise TypeError(f"number must be an int, not {type(self.number).__name__}")
        for name in ("offer_price", "offer_volume", "bid_price", "bid_volume"):
            require_decimal(getattr(self, name), name)
        if self.offer_volume < 0:
            raise ValueError(f"pair {self.number}: an accepted offer volume is zero or more, not {self.offer_volume}")
        if self.bid_volume > 0:
            raise ValueError(f"pair {self.number}: an accepted bid volume is zero or less, not {self.bid_volume}")


@dataclass(frozen=True, slots=True)
class NonDeliveryLine:
    """The part of one accepted offer or bid that was not delivered, and what it costs."""

    pair: int
    side: str  # "offer" or "bid"
    volume: Decimal
    charge: Decimal


@dataclass(frozen=True, slots=True)
class NonDelivery:
    """What was not delivered in the period. A bid's volume is zero or less, like the bid itself."""

    offer_volume: Decimal
    bid_volume: Decimal
    lines: tuple[NonDeliveryLine, ...]

    @property
    def charge(self) -> Decimal:
        """Pounds taken from the unit: zero or more, for a loss multiplier above zero."""
        return sum((line.charge for line in self.lines), ZERO)


def _checked(pairs: Iterable[AcceptedPair], loss_multiplier: Decimal) -> tuple[AcceptedPair, ...]:
    require_decimal(loss_multiplier, "loss_multiplier")
    if loss_multiplier <= 0:
        raise ValueError(f"loss_multiplier must be above zero, not {loss_multiplier}")
    pairs = tuple(pairs)
    numbers = [pair.number for pair in pairs]
    if len(set(numbers)) != len(numbers):
        raise ValueError(f"each pair must appear once, not {sorted(numbers)}")
    return pairs


def cashflow(pairs: Iterable[AcceptedPair], *, loss_multiplier: Decimal) -> Decimal:
    """What the unit is paid for its accepted offers and bids, before any non-delivery charge (3.10 and 3.11).

    Negative means the unit pays. That is usual for a bid: 10 MWh not generated, at £30.

    >>> cashflow([AcceptedPair(-1, bid_price=Decimal(30), bid_volume=Decimal(-10))], loss_multiplier=Decimal(1))
    Decimal('-300')
    """
    return sum(
        (
            (pair.offer_volume * pair.offer_price + pair.bid_volume * pair.bid_price) * loss_multiplier
            for pair in _checked(pairs, loss_multiplier)
        ),
        ZERO,
    )


def non_delivery(
    pairs: Iterable[AcceptedPair],
    *,
    expected_volume: Decimal,
    metered_volume: Decimal,
    system_buy_price: Decimal,
    system_sell_price: Decimal,
    loss_multiplier: Decimal,
) -> NonDelivery:
    """What the unit failed to deliver, and the charge for it (4.8).

    For the expected volume, use Elexon's Period Expected Metered Volume (QME). Don't rebuild it from the plan and the
    accepted volumes: it also counts other balancing services, and some units start from a different figure.

    Falling short of it counts against offers, dearest first. Going over it counts against bids, cheapest first. Neither
    can be more than was accepted. An undelivered offer is charged only for the part of its price above the system buy
    price, and an undelivered bid only for the part below the system sell price.

    The Code does not say how to rank two offers, or two bids, at the same price. The charge is the same either way. The
    lines follow the order you gave the pairs in.

    >>> pairs = [AcceptedPair(1, offer_price=Decimal(90), offer_volume=Decimal(10))]
    >>> non_delivery(pairs, expected_volume=Decimal(10), metered_volume=Decimal(7), system_buy_price=Decimal(50),
    ...     system_sell_price=Decimal(50), loss_multiplier=Decimal(1)).charge
    Decimal('120')
    """
    pairs = _checked(pairs, loss_multiplier)
    for name, value in (
        ("expected_volume", expected_volume),
        ("metered_volume", metered_volume),
        ("system_buy_price", system_buy_price),
        ("system_sell_price", system_sell_price),
    ):
        require_decimal(value, name)

    shortfall = expected_volume - metered_volume
    offer_volume = min(max(shortfall, ZERO), sum((pair.offer_volume for pair in pairs), ZERO))
    bid_volume = max(min(shortfall, ZERO), sum((pair.bid_volume for pair in pairs), ZERO))

    lines = []
    left = offer_volume
    for pair in sorted(pairs, key=lambda pair: pair.offer_price, reverse=True):
        if volume := min(pair.offer_volume, left):
            spread = max(pair.offer_price - system_buy_price, ZERO)
            lines.append(NonDeliveryLine(pair.number, "offer", volume, volume * spread * loss_multiplier))
            left -= volume
    left = bid_volume
    for pair in sorted(pairs, key=lambda pair: pair.bid_price):
        if volume := max(pair.bid_volume, left):
            spread = min(pair.bid_price - system_sell_price, ZERO)
            # Adding zero turns the -0 of a free undelivered bid into 0.
            lines.append(NonDeliveryLine(pair.number, "bid", volume, volume * spread * loss_multiplier + ZERO))
            left -= volume
    return NonDelivery(offer_volume, bid_volume, tuple(lines))

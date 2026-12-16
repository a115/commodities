"""The system price: what it costs, or pays, to be out of balance in Great Britain.

For one settlement period, from the Balancing and Settlement Code, Section T. The grid operator's actions are ranked by
price, and most of them drop out, in this order (Annex T-1):

- small: actions too small to count (paragraph 6);
- arbitrage: energy bought no dearer than other energy was sold (7 and 13);
- netted: what was bought against what was sold, dearest first (9 and 14);
- beyond the last MWh: all but the dearest 1 MWh of what is left (11 and 16).

Between the second and third steps, an action flagged as taken for the grid's own reasons loses its price if it was
dearer than every unflagged one (8). If it is still there after netting, it gets a replacement price (10 and 15). The
system price is the average of what remains, weighted by volume after transmission losses, plus an adjuster (4.4).

You supply the actions with their flags, as Elexon publishes them. This does not work out which instructions were too
short to count as ordinary ones (the CADL flag, paragraph 12) or the reserve scarcity price (3.13).

The text was read in version 47.0, in force from 29 October 2026, with the limits of every version since 1 November
2018. Earlier days averaged 50 MWh or more and are refused. Amounts are Decimal, in pounds per MWh.
Everything is worked out exactly, with no tolerance, and only the answers are rounded, to 28 digits.

Sources: https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges
and, for the size limit that the Code lets its Panel change,
https://bscdocs.elexon.co.uk/guidance-notes/imbalance-pricing-guidance
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from itertools import groupby

from commodities._checks import require_above_zero, require_date, require_decimal, require_int, require_once
from commodities._numbers import ZERO, to_decimal

__all__ = ["FIRST_DAY", "Action", "PricedAction", "SystemPrice", "imbalance_cashflow", "system_price"]

FIRST_DAY = dt.date(2018, 11, 1)
"""The first day whose price came from the last 1 MWh, as now (1.10.2)."""

_SMALL_FROM = ((dt.date(2019, 4, 1), Fraction(1, 10)), (FIRST_DAY, Fraction(1)))  # the size limit, newest first (1.8)
_LAST = Fraction(1)  # MWh that set the price (1.10.2), and that set the replacement price (1.11.1)


@dataclass(frozen=True, slots=True)
class Action:
    """One thing the grid operator did to balance the system: energy bought if the volume is above zero, sold if below.

    An instruction in the Balancing Mechanism has the `pair` and `acceptance` it was taken from. Any other action, which
    Elexon calls a balancing services adjustment action, has neither.

    - `price`: pounds per MWh. For short-term operating reserve (STOR) used in its availability window, give the higher
      of its own price and the reserve scarcity price (3.14). None if Elexon publishes no price.
    - `flagged`: True if any of Elexon's flags is set: SO, CADL or emergency.
    - `loss_multiplier`: the unit's transmission loss multiplier. It is 1 for an adjustment action.

    Raises ValueError if it has a pair and no acceptance, or the reverse; if the loss multiplier is not above zero; if
    an amount is NaN or infinite; or if it has no price and is not flagged. Raises TypeError for a unit that is not a
    str, a pair or acceptance that is not an int, a flag that is not a bool, or an amount that is not a Decimal.
    """

    unit: str
    volume: Decimal
    price: Decimal | None
    pair: int | None = None
    acceptance: int | None = None
    flagged: bool = False
    loss_multiplier: Decimal = Decimal(1)

    def __post_init__(self) -> None:
        if not isinstance(self.unit, str):
            raise TypeError(f"unit must be a str, not {type(self.unit).__name__}")
        if not isinstance(self.flagged, bool):
            raise TypeError(f"flagged must be a bool, not {type(self.flagged).__name__}")
        require_decimal(self.volume, "volume")
        require_above_zero(self.loss_multiplier, "loss_multiplier")
        if (self.pair is None) != (self.acceptance is None):
            raise ValueError(f"{self.unit}: give both the pair and the acceptance, or neither")
        if self.pair is not None and self.acceptance is not None:
            require_int(self.pair, "pair")
            require_int(self.acceptance, "acceptance")
        if self.price is not None:
            require_decimal(self.price, "price")
        elif not self.flagged:
            raise ValueError(f"{self.unit}: an action with no price must be flagged")


@dataclass(frozen=True, slots=True)
class PricedAction:
    """What happened to one action. The five volumes add up to the action's own, and have its sign.

    `used` is the part that set the price. `price` is the price it counted at: its own, the replacement price if
    `repriced`, or None if it lost its price and dropped out before getting another.
    """

    action: Action
    small: Decimal
    arbitrage: Decimal
    netted: Decimal
    beyond_last_mwh: Decimal
    used: Decimal
    price: Decimal | None
    repriced: bool


@dataclass(frozen=True, slots=True)
class SystemPrice:
    """The system price of one settlement period, and how it came about.

    - `price`: pounds per MWh. Since November 2015 it has been the same for buying and selling.
    - `net_volume`: MWh. Above zero, the system was short and the operator bought more than it sold. Below, it was long.
    - `replacement_price`: what stood in for the prices that were lost, or None if none was needed.
    - `actions`: what happened to each action, in the order you gave them.

    The market price sets the price, or the replacement price, only if no priced action is left to do it.
    `from_market_price` says whether that happened.
    """

    price: Decimal
    net_volume: Decimal
    replacement_price: Decimal | None
    from_market_price: bool
    actions: tuple[PricedAction, ...]


@dataclass(slots=True)
class _Row:
    """One action on its way through the steps: how much is left of it, and how much went at each step."""

    action: Action
    side: int  # 1 if bought, -1 if sold
    left: Fraction
    price: Fraction | None
    lost: bool = False  # its price no longer counts, but still says where it ranks until it gets another
    repriced: bool = False
    gone: defaultdict[str, Fraction] = field(default_factory=lambda: defaultdict(Fraction))

    @property
    def rank(self) -> tuple[bool, Fraction]:
        """Higher is dearer for the operator: a high price when buying, a low one when selling, no price above all."""
        return (True, Fraction(0)) if self.price is None else (False, self.price * self.side)

    def lose(self, volume: Fraction, step: str) -> None:
        self.gone[step] += volume
        self.left -= volume

    def outcome(self) -> PricedAction:
        small, arbitrage, netted, used, beyond_last_mwh = (
            to_decimal(volume * self.side)
            for volume in (*(self.gone[step] for step in ("small", "arbitrage", "netted", "used")), self.left)
        )
        counted = self.price is not None and (self.repriced or not self.lost)
        price = to_decimal(self.price) if self.price is not None and counted else None
        return PricedAction(self.action, small, arbitrage, netted, beyond_last_mwh, used, price, self.repriced)


def _total(rows: Iterable[_Row]) -> Fraction:
    return sum((row.left for row in rows), Fraction(0))


def _by_price(rows: Iterable[_Row], *, dearest_first: bool) -> list[list[_Row]]:
    """What is left, in groups of one price. A step that stops part way through a group takes the same share of each."""
    ordered = sorted((row for row in rows if row.left), key=lambda row: row.rank, reverse=dearest_first)
    return [list(group) for _, group in groupby(ordered, key=lambda row: row.rank)]


def _take(group: Sequence[_Row], volume: Fraction, step: str) -> None:
    """Remove a volume from rows of one price, in proportion to their size."""
    share = volume / _total(group)
    for row in group:
        row.lose(row.left * share, step)


def _drop_small(rows: Iterable[_Row], limit: Fraction) -> None:
    """Annex T-1, 6. Instructions that took the same offer, or the same bid, are added together first."""
    together: defaultdict[tuple[object, ...], list[_Row]] = defaultdict(list)
    for place, row in enumerate(rows):
        action = row.action
        alone = (place,) if action.pair is None else (action.unit, action.pair, row.side)
        together[alone].append(row)
    for group in together.values():
        if _total(group) < limit:
            for row in group:
                row.lose(row.left, "small")


def _drop_arbitrage(bought: Iterable[_Row], sold: Iterable[_Row]) -> None:
    """Annex T-1, 13: the dearest sales against the cheapest purchases, for as long as the sale was no cheaper."""
    purchases = _by_price((row for row in bought if row.price is not None), dearest_first=False)
    sales = _by_price((row for row in sold if row.price is not None), dearest_first=False)
    while purchases and sales and purchases[0][0].rank[1] <= -sales[0][0].rank[1]:
        volume = min(_total(purchases[0]), _total(sales[0]))
        _take(purchases[0], volume, "arbitrage")
        _take(sales[0], volume, "arbitrage")
        purchases, sales = (groups if _total(groups[0]) else groups[1:] for groups in (purchases, sales))


def _drop_prices(rows: Iterable[_Row]) -> None:
    """Annex T-1, 8: a flagged action keeps its price only if an unflagged one on its side was at least as dear."""
    rows = [row for row in rows if row.left]
    dearest = max((row.rank for row in rows if not row.action.flagged), default=None)
    for row in rows:
        row.lost = row.action.flagged and (dearest is None or row.rank > dearest)


def _drop_dearest(rows: Iterable[_Row], volume: Fraction) -> None:
    """Annex T-1, 14: net off a volume, dearest first."""
    for group in _by_price(rows, dearest_first=True):
        taken = min(_total(group), volume)
        _take(group, taken, "netted")
        volume -= taken


def _last_mwh(rows: Iterable[_Row]) -> list[tuple[_Row, Fraction]]:
    """The dearest 1 MWh, or all there is if that is less: each row in it, with its volume."""
    wanted, last = _LAST, []
    for group in _by_price(rows, dearest_first=True):
        total = _total(group)
        taken = min(total, wanted)
        last += [(row, row.left * taken / total) for row in group if taken]
        wanted -= taken
    return last


def _average(priced: Iterable[tuple[Fraction | None, Fraction]]) -> Fraction:
    """The average price, weighted by volume."""
    pairs = [(price, volume) for price, volume in priced if price is not None]
    return sum((price * volume for price, volume in pairs), Fraction(0)) / sum(volume for _, volume in pairs)


def _fill_prices(rows: Iterable[_Row], market_price: Fraction) -> tuple[Fraction | None, bool]:
    """Annex T-1, 10 and 15: the replacement price, if one was needed, and whether it was the market price."""
    rows = [row for row in rows if row.left]
    lost = [row for row in rows if row.lost]
    if not lost:
        return None, False
    last = _last_mwh(row for row in rows if not row.lost)
    replacement = _average((row.price, volume) for row, volume in last) if last else market_price
    for row in lost:
        row.price, row.repriced = replacement, True
    return replacement, not last


def system_price(
    settlement_date: dt.date,
    actions: Iterable[Action],
    *,
    market_price: Decimal,
    buy_adjuster: Decimal = ZERO,
    sell_adjuster: Decimal = ZERO,
) -> SystemPrice:
    """The system price of one settlement period, with what happened to each action (4.4 and Annex T-1).

    - `settlement_date`: the rules differ by day. Until 31 March 2019 an action under 1 MWh was too small to count, and
      since then one under 0.1 MWh.
    - `actions`: every action in the period. If one is missing, this can't tell. Volumes are compared with the size
      limit exactly as given. A Decimal can only come close to a volume such as a thirtieth of a MWh, so where
      a total is right at the limit, the number of digits you give can decide whether it counts.
    - `market_price`: the average of Elexon's market index prices, weighted by volume. Give zero if nothing was traded,
      as the Code does. If you don't know the price, that is not zero: check `from_market_price` in the answer.
    - `buy_adjuster`, `sell_adjuster`: the amount added when the system is short, and when it is long. Elexon publishes
      both, and they are nearly always zero.

    To see what would have happened without an action, leave it out and call this again.

    Raises ValueError for a day before 1 November 2018, an instruction given twice, or an amount that is NaN or
    infinite. Raises TypeError for a datetime, or an amount that is not a Decimal.

    >>> from datetime import date
    >>> bought = Action("A", volume=Decimal(30), price=Decimal(80))
    >>> dearer = Action("B", volume=Decimal(10), price=Decimal(95))
    >>> sold = Action("C", volume=Decimal(-10), price=Decimal(40))
    >>> system_price(date(2026, 12, 1), [bought, dearer, sold], market_price=Decimal(70)).price
    Decimal('80')
    """
    require_date(settlement_date, "settlement_date")
    if settlement_date < FIRST_DAY:
        raise ValueError(f"prices before {FIRST_DAY} came from more than the last 1 MWh and are not covered")
    for name, value in (
        ("market_price", market_price),
        ("buy_adjuster", buy_adjuster),
        ("sell_adjuster", sell_adjuster),
    ):
        require_decimal(value, name)
    rows = [
        _Row(
            action,
            side=1 if action.volume > 0 else -1,
            left=abs(Fraction(action.volume)),
            price=None if action.price is None else Fraction(action.price),
        )
        for action in actions
    ]
    # One instruction can buy and sell on the same pair. A volume of zero did neither, so it can't be a second one.
    instructions = (row for row in rows if row.action.pair is not None and row.left)
    require_once(
        ((r.action.unit, r.action.acceptance, r.action.pair, "bought" if r.side > 0 else "sold") for r in instructions),
        "instruction",
    )

    bought, sold = ([row for row in rows if row.side == side] for side in (1, -1))
    _drop_small(rows, next(limit for start, limit in _SMALL_FROM if settlement_date >= start))
    _drop_arbitrage(bought, sold)
    _drop_prices(bought)
    _drop_prices(sold)
    net = _total(bought) - _total(sold)
    smaller = min(_total(bought), _total(sold))
    _drop_dearest(bought, smaller)
    _drop_dearest(sold, smaller)

    replacement, from_market = _fill_prices(rows, Fraction(market_price))
    last = _last_mwh(rows)
    for row, volume in last:
        row.lose(volume, "used")
    if last:
        price = _average((row.price, volume * Fraction(row.action.loss_multiplier)) for row, volume in last)
        price += Fraction(buy_adjuster if net > 0 else sell_adjuster)
    else:
        price, from_market = Fraction(market_price), True
    return SystemPrice(
        price=to_decimal(price),
        net_volume=to_decimal(net),
        replacement_price=None if replacement is None else to_decimal(replacement),
        from_market_price=from_market,
        actions=tuple(row.outcome() for row in rows),
    )


def imbalance_cashflow(volume: Decimal, *, price: Decimal) -> Decimal:
    """What a company is paid for its imbalance in one settlement period (4.7.1). Negative means it pays.

    The volume is its account's energy imbalance, in MWh: above zero if it had more energy than it sold. The sign is the
    same as in `cashflow`. The Code's own figure has the opposite sign, because there a positive one is a debit (1.2.3).

    Raises ValueError for an amount that is NaN or infinite. Raises TypeError for one that is not a Decimal.

    >>> imbalance_cashflow(Decimal(-5), price=Decimal(80))
    Decimal('-400')
    """
    require_decimal(volume, "volume")
    require_decimal(price, "price")
    return to_decimal(Fraction(volume) * Fraction(price))

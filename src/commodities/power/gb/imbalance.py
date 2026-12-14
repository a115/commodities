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
2018. Earlier days averaged 50 MWh or more and are refused. Amounts are Decimal, in pounds per MWh, and not rounded.

Sources: https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges
and, for the size limit that the Code lets its Panel change,
https://bscdocs.elexon.co.uk/guidance-notes/imbalance-pricing-guidance
"""

from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from itertools import groupby

from commodities._checks import require_date, require_decimal
from commodities.power.gb.balancing import ZERO, _decimal, _require_int

__all__ = ["FIRST_DAY", "Action", "PricedAction", "SystemPrice", "imbalance_cashflow", "system_price"]

FIRST_DAY = dt.date(2018, 11, 1)
"""The first day whose price came from the last 1 MWh, as now (1.10.2)."""

_SMALL_FROM = ((dt.date(2019, 4, 1), Fraction(1, 10)), (FIRST_DAY, Fraction(1)))  # the size limit, newest first (1.8)
_LAST = Fraction(1)  # MWh that set the price (1.10.2), and that set the replacement price (1.11.1)
# Elexon publishes volumes as rounded binary fractions, so 0.1 MWh can arrive as 0.09999999999999999. Anything closer
# than this, in MWh, is the same volume.
_SAME = Fraction(1, 10**9)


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
        require_decimal(self.loss_multiplier, "loss_multiplier")
        if self.loss_multiplier <= 0:
            raise ValueError(f"loss_multiplier must be above zero, not {self.loss_multiplier}")
        if (self.pair is None) != (self.acceptance is None):
            raise ValueError(f"{self.unit}: give both the pair and the acceptance, or neither")
        if self.pair is not None and self.acceptance is not None:
            _require_int(self.pair, "pair")
            _require_int(self.acceptance, "acceptance")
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
    """One action on its way through the steps: what is left of it, and where the rest went."""

    action: Action
    side: int  # 1 if bought, -1 if sold
    left: Fraction
    price: Fraction | None
    flagged: bool
    lost: bool = False  # its price no longer counts, but still says where it ranks until it gets another
    repriced: bool = False
    gone: dict[str, Fraction] = field(default_factory=dict)

    @property
    def rank(self) -> tuple[bool, Fraction]:
        """Higher is dearer for the operator: a high price when buying, a low one when selling, no price above all."""
        return (True, Fraction(0)) if self.price is None else (False, self.price * self.side)

    def lose(self, volume: Fraction, step: str) -> None:
        self.gone[step] = self.gone.get(step, Fraction(0)) + volume
        self.left -= volume


def _total(rows: Iterable[_Row]) -> Fraction:
    return sum((row.left for row in rows), Fraction(0))


def _present(rows: Iterable[_Row]) -> list[_Row]:
    return [row for row in rows if row.left]


def _by_price(rows: Iterable[_Row], *, dearest_first: bool) -> list[list[_Row]]:
    """The rows in groups of one price. A step that stops part way through a group takes the same share of each row."""
    ordered = sorted(_present(rows), key=lambda row: row.rank, reverse=dearest_first)
    return [list(group) for _, group in groupby(ordered, key=lambda row: row.rank)]


def _take(group: Sequence[_Row], volume: Fraction, step: str) -> Fraction:
    """Remove up to a volume from rows of one price, in proportion to their size, and say how much went."""
    total = _total(group)
    taken = total if total - volume <= _SAME else volume
    for row in group:
        row.lose(row.left * taken / total, step)
    return taken


def _drop_small(rows: Iterable[_Row], limit: Fraction) -> None:
    """Annex T-1, 6. Instructions that took the same offer, or the same bid, are added together first."""
    together: defaultdict[tuple[object, ...], list[_Row]] = defaultdict(list)
    for place, row in enumerate(rows):
        action = row.action
        alone = (place,) if action.pair is None else (action.unit, action.pair, row.side)
        together[alone].append(row)
    for group in together.values():
        if _total(group) <= limit - _SAME:
            for row in group:
                row.lose(row.left, "small")


def _drop_arbitrage(bought: Sequence[_Row], sold: Sequence[_Row]) -> None:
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
    rows = _present(rows)
    dearest = max((row.rank for row in rows if not row.flagged), default=None)
    for row in rows:
        row.lost = row.flagged and (dearest is None or row.rank > dearest)


def _drop_dearest(rows: Iterable[_Row], volume: Fraction) -> None:
    """Annex T-1, 14: net off a volume, dearest first."""
    for group in _by_price(rows, dearest_first=True):
        if volume <= 0:
            return
        volume -= _take(group, volume, "netted")


def _last_mwh(rows: Iterable[_Row]) -> Iterator[tuple[_Row, Fraction]]:
    """The dearest 1 MWh, or all there is if that is less: each row in it, with its volume."""
    wanted = _LAST
    for group in _by_price(rows, dearest_first=True):
        total = _total(group)
        share = min(Fraction(1), wanted / total)
        yield from ((row, row.left * share) for row in group)
        wanted -= total * share
        if wanted <= _SAME:
            return


def _average(weighed: Iterable[tuple[Fraction, Fraction]]) -> Fraction:
    pairs = list(weighed)
    return sum((price * weight for price, weight in pairs), Fraction(0)) / sum(weight for _, weight in pairs)


def _fill_prices(rows: Iterable[_Row], market_price: Fraction) -> tuple[Fraction | None, bool]:
    """Annex T-1, 10 and 15: the replacement price, if one was needed, and whether it was the market price."""
    rows = _present(rows)
    lost = [row for row in rows if row.lost]
    if not lost:
        return None, False
    last = [(row.price, volume) for row, volume in _last_mwh(row for row in rows if not row.lost)]
    replacement = _average((price, volume) for price, volume in last if price is not None) if last else market_price
    for row in lost:
        row.price, row.repriced = replacement, True
    return replacement, not last


def _outcome(row: _Row, used: Fraction) -> PricedAction:
    small, arbitrage, netted, beyond, last = (
        _decimal(volume * row.side)
        for volume in (
            *(row.gone.get(step, Fraction(0)) for step in ("small", "arbitrage", "netted")),
            row.left - used,
            used,
        )
    )
    price = None if row.price is None or (row.lost and not row.repriced) else _decimal(row.price)
    return PricedAction(row.action, small, arbitrage, netted, beyond, last, price, row.repriced)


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
    - `actions`: every action in the period. If one is missing, this can't tell.
    - `market_price`: the average of Elexon's market index prices, weighted by volume. Give zero if there was no volume,
      as the Code does. It is needed only if no priced action is left.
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
            flagged=action.flagged,
        )
        for action in actions
    ]
    seen = Counter(
        (r.action.unit, r.action.acceptance, r.action.pair, r.side) for r in rows if r.action.pair is not None
    )
    if twice := [key[:3] for key, count in seen.items() if count > 1]:
        raise ValueError(f"each instruction must appear once for each pair, not {twice[0]}")

    bought, sold = ([row for row in rows if row.side == side] for side in (1, -1))
    _drop_small(rows, next(limit for start, limit in _SMALL_FROM if settlement_date >= start))
    _drop_arbitrage(bought, sold)
    _drop_prices(bought)
    _drop_prices(sold)
    net = _total(bought) - _total(sold)
    if abs(net) <= _SAME:
        net = Fraction(0)
    smaller = min(_total(bought), _total(sold))
    _drop_dearest(bought, smaller)
    _drop_dearest(sold, smaller)

    replacement, from_market = _fill_prices(rows, Fraction(market_price))
    used = {id(row): volume for row, volume in _last_mwh(rows)}
    weighed = [
        (row.price, used[id(row)] * Fraction(row.action.loss_multiplier))
        for row in rows
        if id(row) in used and row.price is not None
    ]
    if weighed:
        price = _average(weighed) + Fraction(buy_adjuster if net > 0 else sell_adjuster)
    else:
        price, from_market = Fraction(market_price), True
    return SystemPrice(
        price=_decimal(price),
        net_volume=_decimal(net),
        replacement_price=None if replacement is None else _decimal(replacement),
        from_market_price=from_market,
        actions=tuple(_outcome(row, used.get(id(row), Fraction(0))) for row in rows),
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
    return _decimal(Fraction(volume) * Fraction(price))

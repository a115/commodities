"""What the Balancing Mechanism accepts from a power station, a battery or any other BM Unit, and what it pays.

For one settlement period, from the Balancing and Settlement Code, Section T:

- the accepted volumes (3.1 to 3.9): how much of each offer and bid the instructions took, from the unit's plan;
- the cashflow (3.10 and 3.11): each accepted volume, times its price, times the transmission loss multiplier;
- the non-delivery charge (4.8): what is taken back when the meter shows less than was expected.

The net is the cashflow less the charge.

The text was read in version 47.0, in force from 29 October 2026. Earlier versions also counted Replacement Reserve.
This library leaves it out, so it does not cover a unit in a period where it had any.

Elexon publishes the plans, offers, bids and instructions. The expected and metered volumes and the loss multiplier are
in its settlement files. Amounts are Decimal, in pounds, and not rounded. Volumes are in MWh.

Sources: https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges
and, for how instructions are numbered, paragraph 5.3.1 of
https://bscdocs.elexon.co.uk/bsc/bsc-section-q-balancing-mechanism-activities
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Context, Decimal
from fractions import Fraction
from itertools import combinations, pairwise

from commodities._checks import require_aware, require_decimal
from commodities.power.gb import SettlementPeriod

__all__ = [
    "Acceptance",
    "AcceptedLine",
    "AcceptedPair",
    "AcceptedVolumes",
    "BidOffer",
    "NonDelivery",
    "NonDeliveryLine",
    "Ramp",
    "accepted_volumes",
    "cashflow",
    "non_delivery",
]

ZERO = Decimal(0)


def _require_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, not {type(value).__name__}")


@dataclass(frozen=True, slots=True)
class Ramp:
    """A straight line from one level to another: one row of Elexon's physical notifications or acceptances.

    Raises ValueError if it does not end after it starts, if either time has no timezone or was skipped by the clocks,
    or if a level is NaN or infinite. Raises TypeError for a time that is not a datetime or a level that is not a
    Decimal.
    """

    start: dt.datetime
    end: dt.datetime
    start_mw: Decimal
    end_mw: Decimal

    def __post_init__(self) -> None:
        # In UTC, because Python ignores a clock change when it subtracts two times in the same timezone.
        object.__setattr__(self, "start", require_aware(self.start, "start"))
        object.__setattr__(self, "end", require_aware(self.end, "end"))
        if self.start >= self.end:
            raise ValueError(f"a ramp must end after it starts, not {self.start} to {self.end}")
        require_decimal(self.start_mw, "start_mw")
        require_decimal(self.end_mw, "end_mw")


@dataclass(frozen=True, slots=True)
class BidOffer:
    """One bid-offer pair as the unit submitted it: how far it will move from its plan, and its two prices.

    Pairs 1, 2, 3 and up stack above the plan, so their MW is zero or more. Pairs -1, -2, -3 and down stack below it, so
    theirs is zero or less. Elexon's files use the same signs. The offer price can't be below the bid price.

    Raises ValueError if any of that is broken, or if an amount is NaN or infinite. Raises TypeError for a number that
    is not an int or an amount that is not a Decimal.
    """

    number: int
    mw: Decimal
    offer_price: Decimal
    bid_price: Decimal

    def __post_init__(self) -> None:
        _require_int(self.number, "number")
        for name in ("mw", "offer_price", "bid_price"):
            require_decimal(getattr(self, name), name)
        if self.number == 0:
            raise ValueError("pairs are numbered from 1 up and from -1 down; there is no pair 0")
        if self.mw * self.number < 0:
            raise ValueError(f"pair {self.number} and its MW must have the same sign, not {self.mw}")
        if self.offer_price < self.bid_price:
            raise ValueError(
                f"pair {self.number}: the offer price, {self.offer_price}, is below the bid price, {self.bid_price}"
            )


@dataclass(frozen=True, slots=True)
class Acceptance:
    """One instruction to the unit: its number, and the levels the unit must follow.

    Raises ValueError if it has no ramps, or if they leave a gap or overlap. Raises TypeError for a number that is not
    an int.
    """

    number: int
    ramps: tuple[Ramp, ...]

    def __post_init__(self) -> None:
        _require_int(self.number, "number")
        object.__setattr__(self, "ramps", _in_order(self.ramps, f"acceptance {self.number}"))


@dataclass(frozen=True, slots=True)
class AcceptedLine:
    """What one acceptance took from one pair, in MWh."""

    acceptance: int
    pair: int
    offer_volume: Decimal
    bid_volume: Decimal


@dataclass(frozen=True, slots=True)
class AcceptedPair:
    """One bid-offer pair: its two prices, and how much of each was accepted in the period.

    An offer raises output or cuts demand, so its volume is zero or more. A bid does the opposite, so its volume is
    zero or less. Elexon's files use the same signs.

    Raises ValueError for a volume with the wrong sign, or an amount that is NaN or infinite. Raises TypeError for a
    number that is not an int or an amount that is not a Decimal.
    """

    number: int
    offer_price: Decimal = ZERO
    offer_volume: Decimal = ZERO
    bid_price: Decimal = ZERO
    bid_volume: Decimal = ZERO

    def __post_init__(self) -> None:
        _require_int(self.number, "number")
        for name in ("offer_price", "offer_volume", "bid_price", "bid_volume"):
            require_decimal(getattr(self, name), name)
        if self.offer_volume < 0:
            raise ValueError(f"pair {self.number}: an accepted offer volume is zero or more, not {self.offer_volume}")
        if self.bid_volume > 0:
            raise ValueError(f"pair {self.number}: an accepted bid volume is zero or less, not {self.bid_volume}")


@dataclass(frozen=True, slots=True)
class AcceptedVolumes:
    """The volumes accepted in one settlement period: per pair, ready for `cashflow`, and per acceptance and pair."""

    pairs: tuple[AcceptedPair, ...]
    lines: tuple[AcceptedLine, ...]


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


def _in_order(ramps: Iterable[Ramp], name: str) -> tuple[Ramp, ...]:
    """The ramps by time. Elexon's files often repeat a row, which does no harm. A gap or an overlap does."""
    ordered = tuple(sorted(set(ramps), key=lambda ramp: ramp.start))
    if not ordered:
        raise ValueError(f"{name} has no ramps")
    for one, two in pairwise(ordered):
        if one.end != two.start:
            raise ValueError(f"{name} has {'a gap' if one.end < two.start else 'an overlap'} at {one.end}")
    return ordered


# A straight line over a stretch of time: its level at the start and at the end.
_Line = tuple[Fraction, Fraction]


def _line(ramps: Sequence[Ramp], start: dt.datetime, end: dt.datetime) -> _Line | None:
    """The ramps between two times that no ramp starts or ends between, or None where there are none."""
    for ramp in ramps:
        if ramp.start <= start and end <= ramp.end:
            first, rise = Fraction(ramp.start_mw), Fraction(ramp.end_mw) - Fraction(ramp.start_mw)
            length = ramp.end - ramp.start
            return first + rise * _share(start - ramp.start, length), first + rise * _share(end - ramp.start, length)
    return None


def _share(part: dt.timedelta, whole: dt.timedelta) -> Fraction:
    tick = dt.timedelta.resolution
    return Fraction(part // tick, whole // tick)


def _crossings(lines: Iterable[_Line]) -> list[Fraction]:
    """Where any two of the lines cross, as shares of the stretch, with its two ends."""
    cuts = {Fraction(0), Fraction(1)}
    for one, two in combinations(set(lines), 2):
        before, after = one[0] - two[0], one[1] - two[1]
        if before * after < 0:
            cuts.add(before / (before - after))
    return sorted(cuts)


def _side(pairs: Iterable[BidOffer], side: int) -> list[tuple[int, Fraction]]:
    """The pairs above the plan (side 1) or below it (-1), nearest first, each with how far it reaches from the plan."""
    reach, out = Fraction(0), []
    ordered = sorted((pair for pair in pairs if pair.number * side > 0), key=lambda pair: abs(pair.number))
    for place, pair in enumerate(ordered, start=1):
        if pair.number != place * side:
            raise ValueError(
                f"pair {place * side} is missing: there is a pair {pair.number}, and they count from {side}"
            )
        reach += Fraction(pair.mw)
        out.append((pair.number, reach))
    return out


def _slices(
    plan: Fraction, sides: Iterable[tuple[int, list[tuple[int, Fraction]]]], levels: Sequence[Fraction]
) -> list[tuple[int, Fraction, Fraction]]:
    """Each pair's slice of MW at one moment: its number, bottom and top (3.4A, 3.4B and 3.5)."""
    slices = []
    for side, reaches in sides:
        near = plan
        tops = [(number, plan + reach) for number, reach in reaches]
        far = max([*levels, tops[-1][1] if tops else plan], key=lambda level: level * side)
        if tops and plan * side >= 0:
            tops[-1] = (tops[-1][0], far)  # the last pair stretches to cover every instruction
        else:
            tops.append(((tops[-1][0] if tops else 0) + side, far))  # a pair nobody submitted, priced at zero
        for number, top in tops:
            slices.append((number, min(near, top), max(near, top)))
            near = top
    return slices


def _moves(
    period: SettlementPeriod, plan: Sequence[Ramp], pairs: Sequence[BidOffer], issued: Sequence[Acceptance]
) -> Iterator[tuple[int, int, Fraction]]:
    """Every move an instruction makes through a pair: its number, the pair's, and the MWh, below zero if downwards."""
    times = {period.start, period.end}
    for ramp in (*plan, *(ramp for acceptance in issued for ramp in acceptance.ramps)):
        times.update(time for time in (ramp.start, ramp.end) if period.start < time < period.end)

    sides = [(side, _side(pairs, side)) for side in (1, -1)]
    for start, end in pairwise(sorted(times)):
        planned = _line(plan, start, end)
        assert planned is not None  # noqa: S101 (the plan covers the whole period, so this can't happen)
        # Where an instruction says nothing, the one before it still holds.
        path = [planned]
        for acceptance in issued:
            path.append(_line(acceptance.ramps, start, end) or path[-1])
        edges = [(planned[0] + reach, planned[1] + reach) for _, reaches in sides for _, reach in reaches]
        # Between two cuts no line crosses another, so every slice is straight and its middle is its average.
        for a, b in pairwise(_crossings([*path, *edges, (Fraction(0), Fraction(0))])):
            levels = [first + (last - first) * (a + b) / 2 for first, last in path]
            hours = (b - a) * _share(end - start, dt.timedelta(hours=1))
            for number, bottom, top in _slices(levels[0], sides, levels):
                for acceptance, (before, after) in zip(issued, pairwise(levels), strict=True):
                    moved = (min(max(after, bottom), top) - min(max(before, bottom), top)) * hours
                    if moved:
                        yield acceptance.number, number, moved


def accepted_volumes(
    period: SettlementPeriod, *, plan: Iterable[Ramp], pairs: Iterable[BidOffer], acceptances: Iterable[Acceptance]
) -> AcceptedVolumes:
    """How much of each bid-offer pair was accepted in the period, from data Elexon publishes for everyone (3.1 to 3.9).

    - `plan`: the unit's final physical notification. It must cover the whole period.
    - `pairs`: the bid-offer pairs it submitted for the period.
    - `acceptances`: every instruction with a level in the period, including those issued in an earlier one.

    Each instruction is measured against the one before it, and the first against the plan. So undoing a bid counts as
    an offer on the same pair, and both are paid. One instruction can take both an offer and a bid from the same pair.

    Instructions apply in the order of their numbers. The Code says the order of their times (3.6.1), and the numbers
    should follow the times (Section Q, 5.3.1). Now and then two are the wrong way round, and Elexon's published volumes
    then follow the numbers.

    The Code fills in a plan with missing values, with zero if it has to (3.2). This refuses one, because a final plan
    covers the whole period, so a missing value means a missing row.

    Raises ValueError if the plan has a gap or an overlap, or does not cover the period; if a pair or an instruction
    appears twice; or if a pair is missing, such as the second when there is a third.

    >>> from datetime import date
    >>> period = SettlementPeriod(date(2026, 12, 1), 20)
    >>> half_hour = lambda mw: (Ramp(period.start, period.end, Decimal(mw), Decimal(mw)),)
    >>> accepted_volumes(
    ...     period,
    ...     plan=half_hour(0),
    ...     pairs=[BidOffer(1, mw=Decimal(50), offer_price=Decimal(90), bid_price=Decimal(70))],
    ...     acceptances=[Acceptance(1, half_hour(20))],
    ... ).pairs[0].offer_volume
    Decimal('10')
    """
    plan = _in_order(plan, "the plan")
    if plan[0].start > period.start or plan[-1].end < period.end:
        raise ValueError(f"the plan must cover the whole period, {period.start} to {period.end}")
    pairs = tuple(sorted(pairs, key=lambda pair: pair.number))
    issued = sorted(acceptances, key=lambda acceptance: acceptance.number)
    for name, numbers in (("pair", [p.number for p in pairs]), ("acceptance", [a.number for a in issued])):
        if len(set(numbers)) != len(numbers):
            raise ValueError(f"each {name} must appear once, not {sorted(numbers)}")

    offers: defaultdict[tuple[int, int], Fraction] = defaultdict(Fraction)
    bids: defaultdict[tuple[int, int], Fraction] = defaultdict(Fraction)
    for acceptance, pair, moved in _moves(period, plan, pairs, issued):
        (offers if moved > 0 else bids)[acceptance, pair] += moved

    lines = tuple(
        AcceptedLine(acceptance, pair, _decimal(offers[acceptance, pair]), _decimal(bids[acceptance, pair]))
        for acceptance, pair in sorted({*offers, *bids})
    )

    def total(side: dict[tuple[int, int], Fraction], pair: int) -> Decimal:
        return _decimal(sum((volume for (_, number), volume in side.items() if number == pair), Fraction(0)))

    submitted = {pair.number: pair for pair in pairs}
    return AcceptedVolumes(
        tuple(
            AcceptedPair(
                number,
                offer_price=submitted[number].offer_price if number in submitted else ZERO,
                offer_volume=total(offers, number),
                bid_price=submitted[number].bid_price if number in submitted else ZERO,
                bid_volume=total(bids, number),
            )
            for number in sorted({*submitted, *(line.pair for line in lines)})
        ),
        lines,
    )


def _decimal(value: Fraction) -> Decimal:
    return Context(prec=28).divide(Decimal(value.numerator), Decimal(value.denominator))


def cashflow(pairs: Iterable[AcceptedPair], *, loss_multiplier: Decimal) -> Decimal:
    """What the unit is paid for its accepted offers and bids, before any non-delivery charge (3.10 and 3.11).

    Negative means the unit pays. That is usual for a bid: 10 MWh not generated, at £30.

    Raises ValueError if a pair appears twice, or the loss multiplier is not a finite number above zero. Raises
    TypeError if the loss multiplier is not a Decimal.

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

    Raises ValueError if a pair appears twice, the loss multiplier is not above zero, or an amount is NaN or infinite.
    Raises TypeError for an amount that is not a Decimal.

    >>> pairs = [AcceptedPair(1, offer_price=Decimal(90), offer_volume=Decimal(10))]
    >>> non_delivery(
    ...     pairs,
    ...     expected_volume=Decimal(10),
    ...     metered_volume=Decimal(7),
    ...     system_buy_price=Decimal(50),
    ...     system_sell_price=Decimal(50),
    ...     loss_multiplier=Decimal(1),
    ... ).charge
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

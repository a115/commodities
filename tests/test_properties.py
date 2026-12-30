"""What must hold for any plan, pairs and instructions, not only the hand-worked ones."""

import datetime as dt
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import pairwise, permutations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities._numbers import to_decimal
from commodities.power.gb import SettlementPeriod
from commodities.power.gb.balancing import (
    Acceptance,
    AcceptedPair,
    AcceptedVolumes,
    BidOffer,
    Ramp,
    accepted_volumes,
    cashflow,
    non_delivery,
)

PERIOD = SettlementPeriod(dt.date(2026, 12, 1), 20)
TINY = Decimal("1e-20")
Points = list[tuple[float, float]]  # (minutes from the start of the period, MW), all exact in binary

levels = st.integers(-60, 60)
sizes = st.lists(st.integers(0, 40), max_size=5)


@st.composite
def paths(draw: st.DrawFn, *, whole: bool) -> Points:
    """A path through some points, either across the whole period or anywhere around it."""
    ends = {0, 30} if whole else set(draw(st.lists(st.integers(-40, 60), min_size=2, max_size=2, unique=True)))
    between = draw(st.sets(st.integers(min(ends) + 1, max(ends)), max_size=3))
    return [(minute, draw(levels)) for minute in sorted(ends | between)]


def ramps(points: Points, sign: int = 1) -> tuple[Ramp, ...]:
    def at(minute: float) -> dt.datetime:
        return PERIOD.start + dt.timedelta(minutes=minute)

    return tuple(Ramp(at(a), at(b), Decimal(sign * x), Decimal(sign * y)) for (a, x), (b, y) in pairwise(points))


def work_out(plan: Points, up: list[int], down: list[int], paths: list[Points], sign: int = 1) -> AcceptedVolumes:
    zero = Decimal(0)
    above = [BidOffer(number * sign, Decimal(mw * sign), zero, zero) for number, mw in enumerate(up, 1)]
    below = [BidOffer(-number * sign, Decimal(-mw * sign), zero, zero) for number, mw in enumerate(down, 1)]
    issued = [Acceptance(number, ramps(points, sign)) for number, points in enumerate(paths, 1)]
    return accepted_volumes(PERIOD, plan=ramps(plan, sign), pairs=[*above, *below], acceptances=issued)


def energy(points: Points) -> Decimal:
    """The MWh under a path across the whole period."""
    area = sum((Fraction((b - a) * (x + y)) / 120 for (a, x), (b, y) in pairwise(points)), Fraction(0))
    return Decimal(area.numerator) / area.denominator


@given(paths(whole=True), sizes, sizes, st.lists(paths(whole=False), max_size=3), paths(whole=True))
def test_the_volumes_add_up_to_the_move_from_the_plan_to_the_last_instruction(
    plan: Points, up: list[int], down: list[int], earlier: list[Points], last: Points
) -> None:
    result = work_out(plan, up, down, [*earlier, last])
    total = sum((line.offer_volume + line.bid_volume for line in result.lines), Decimal(0))
    assert abs(total - (energy(last) - energy(plan))) < TINY
    by_pair = sum((pair.offer_volume + pair.bid_volume for pair in result.pairs), Decimal(0))
    assert abs(total - by_pair) < TINY


@given(paths(whole=True), sizes, sizes, st.lists(paths(whole=False), max_size=3))
def test_upside_down_every_offer_is_a_bid(
    plan: Points, up: list[int], down: list[int], instructions: list[Points]
) -> None:
    result = work_out(plan, up, down, instructions)
    mirrored = work_out(plan, up, down, instructions, sign=-1)
    assert {(x.acceptance, x.pair, x.offer_volume, x.bid_volume) for x in result.lines} == {
        (x.acceptance, -x.pair, -x.bid_volume, -x.offer_volume) for x in mirrored.lines
    }


def halved(points: Points) -> Points:
    """The same path, with a point added in the middle of each ramp."""
    middles = [((a + b) / 2, (x + y) / 2) for (a, x), (b, y) in pairwise(points)]
    return sorted([*points, *middles])


@given(paths(whole=True), sizes, sizes, st.lists(paths(whole=False), max_size=3))
def test_writing_a_ramp_as_two_halves_changes_nothing(
    plan: Points, up: list[int], down: list[int], instructions: list[Points]
) -> None:
    result = work_out(plan, up, down, instructions)
    assert result == work_out(halved(plan), up, down, [halved(points) for points in instructions])


@given(paths(whole=True), sizes, sizes, st.lists(paths(whole=False), max_size=3))
def test_repeating_an_instruction_moves_nothing_more(
    plan: Points, up: list[int], down: list[int], instructions: list[Points]
) -> None:
    once = work_out(plan, up, down, [*instructions, plan])
    twice = work_out(plan, up, down, [*instructions, plan, plan])
    assert once.lines == twice.lines


THIRD = Decimal("0.3333333333333333333333333333")
amounts = st.sampled_from([Decimal(0), THIRD, 2 * THIRD, Decimal("0.1"), Decimal(10), Decimal(1000)])
money = st.integers(-3, 9).map(lambda n: Decimal(n * 10))


@given(
    st.lists(st.tuples(money, amounts, money, amounts), max_size=4),
    st.tuples(amounts, amounts),
    st.tuples(money, money),
    st.sampled_from([Decimal(1), Decimal("0.987654321")]),
)
def test_non_delivery_worked_out_a_second_way(
    given_pairs: list[tuple[Decimal, Decimal, Decimal, Decimal]],
    meter: tuple[Decimal, Decimal],
    system: tuple[Decimal, Decimal],
    loss: Decimal,
) -> None:
    """In exact fractions, and with no running total: a pair gets what is left after every pair that ranks before it."""
    pairs = [AcceptedPair(n, offer, up, bid, -down) for n, (offer, up, bid, down) in enumerate(given_pairs, 1)]
    (expected, metered), (buy, sell) = meter, system
    gap = Fraction(expected) - Fraction(metered)
    sides = {
        "offer": (1, buy, [(-p.offer_price, p.number, Fraction(p.offer_volume), p.offer_price) for p in pairs]),
        "bid": (-1, sell, [(p.bid_price, p.number, -Fraction(p.bid_volume), p.bid_price) for p in pairs]),
    }
    lines, totals = [], []
    for side, (sign, against, ranked) in sides.items():
        totals.append(to_decimal(sign * min(max(sign * gap, Fraction(0)), sum((r[2] for r in ranked), Fraction(0)))))
        for rank, number, size, price in sorted(ranked):
            before = sum((r[2] for r in ranked if r[:2] < (rank, number)), Fraction(0))
            volume = min(max(sign * gap - before, Fraction(0)), size)
            worse = max(sign * (Fraction(price) - Fraction(against)), Fraction(0))
            if volume:
                lines.append((number, side, to_decimal(sign * volume), to_decimal(volume * worse * Fraction(loss))))
    paid = sum(
        Fraction(p.offer_volume) * Fraction(p.offer_price) + Fraction(p.bid_volume) * Fraction(p.bid_price)
        for p in pairs
    )
    for order in permutations(pairs):
        result = non_delivery(
            order,
            expected_volume=expected,
            metered_volume=metered,
            system_buy_price=buy,
            system_sell_price=sell,
            loss_multiplier=loss,
        )
        assert [result.offer_volume, result.bid_volume] == totals
        assert cashflow(order, loss_multiplier=loss) == to_decimal(Fraction(paid) * Fraction(loss))
        if order == tuple(pairs):  # pairs at one price are taken in the order given
            assert [(x.pair, x.side, x.volume, x.charge) for x in result.lines] == lines


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize(("level", "step"), [("100", "1E-17"), ("1E+400", "1"), ("1E+400", "1E-17")])
def test_no_digit_is_lost_however_large_or_small_the_levels(level: str, step: str, sign: int) -> None:
    """A float keeps 17 digits and stops at about 1E+308, so nothing on the way to the answer can be one."""

    def flat(mw: Fraction) -> tuple[Ramp, ...]:
        with localcontext(prec=1_000):
            exact = Decimal(mw.numerator) / mw.denominator
        return (Ramp(PERIOD.start, PERIOD.end, exact, exact),)

    plan, moved = sign * Fraction(level), sign * Fraction(step)
    for pairs in ([], [BidOffer(sign, sign * Decimal(1), Decimal(0), Decimal(0))]):
        result = accepted_volumes(PERIOD, plan=flat(plan), pairs=pairs, acceptances=[Acceptance(1, flat(plan + moved))])
        assert [line.offer_volume + line.bid_volume for line in result.lines] == [Decimal(step) * sign / 2]


def test_a_pair_with_an_enormous_number_is_refused_like_any_other() -> None:
    for sign in (1, -1):
        pair = BidOffer(sign * 10**400, Decimal(0), Decimal(0), Decimal(0))
        with pytest.raises(ValueError, match=f"pair {sign} is missing"):
            accepted_volumes(PERIOD, plan=ramps([(0, 0), (30, 0)]), pairs=[pair], acceptances=[])

"""What must hold for any plan, pairs and instructions, not only the hand-worked ones."""

import datetime as dt
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise

from hypothesis import given
from hypothesis import strategies as st

from commodities.power.gb import SettlementPeriod
from commodities.power.gb.balancing import Acceptance, AcceptedVolumes, BidOffer, Ramp, accepted_volumes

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

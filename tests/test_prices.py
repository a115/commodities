"""Average, implied and capture prices: cases worked out by hand, planted mistakes, and a second way of counting."""

import datetime as dt
import json
import math
import re
from collections.abc import Callable
from contextlib import suppress
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations, combinations_with_replacement
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities._numbers import to_decimal
from commodities.power import _periods, delivery, prices
from commodities.power.delivery import (
    EEX_EUROPE,
    EEX_GERMANY,
    ICE_BRITAIN,
    OMIP_IBERIA,
    Convention,
    Delivery,
    Interval,
    month,
)
from commodities.power.prices import (
    average_price,
    capture_price,
    capture_rate,
    implied_price,
    volume_weighted_price,
)

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "power_prices.json").read_text(encoding="utf-8"))
CONTRACTS = {"EEX Germany": EEX_GERMANY, "ICE Britain": ICE_BRITAIN, "OMIP Iberia": OMIP_IBERIA}


def delivery_of(case: Any) -> Delivery:
    shape, *hours = case["shape"]
    kind, *on = case["days"]
    if kind in {"days", "weekdays"}:
        listed = delivery.days(*map(dt.date.fromisoformat, on))
        listed = tuple(day for day in listed if kind == "days" or day.weekday() < 5)
    else:
        listed = getattr(delivery, kind)(*on)
    if shape == "efa_block":
        return delivery.efa_block(listed, *hours)
    answer: Delivery = getattr(CONTRACTS[case["contract"]], shape)(listed, *hours)
    return answer


def average(case: Any, rules: ModuleType = prices, number: Callable[[str], Any] = Decimal) -> Any:
    given = [(dt.datetime.fromisoformat(start), number(price)) for start, price in case["prices"]]
    return rules.average_price(delivery_of(case["delivery"]), given, minutes=case["minutes"])


def implied(case: Any, rules: ModuleType = prices, number: Callable[[str], Any] = Decimal) -> Any:
    known = [(delivery_of(part), number(price)) for part, price in case["known"]]
    return rules.implied_price(delivery_of(case["target"]), known)


def weighted(case: Any, rules: ModuleType = prices, number: Callable[[str], Any] = Decimal) -> Any:
    given_prices = [(dt.datetime.fromisoformat(start), number(price)) for start, price in case["prices"]]
    volumes = [(dt.datetime.fromisoformat(start), number(volume)) for start, volume in case["volumes"]]
    rule = getattr(rules, case["rule"])
    lasts = {} if "volume_minutes" not in case else {_lasts(case["rule"]): case["volume_minutes"]}
    return rule(delivery_of(case["delivery"]), given_prices, volumes, minutes=case["minutes"], **lasts)


def _lasts(rule: str) -> str:
    return "volume_minutes" if rule == "volume_weighted_price" else "generation_minutes"


WORKED = [(average, case, case["average"]) for case in CASES["average"]]
WORKED += [(implied, case, case["price"]) for case in CASES["implied"]]
WORKED += [(weighted, case, case["answer"]) for case in CASES["weighted"]]
REFUSED = [(average, case) for case in CASES["average_refused"]] + [
    (implied, case) for case in CASES["implied_refused"]
]
REFUSED += [(weighted, case) for case in CASES["weighted_refused"]]


@pytest.mark.parametrize(("work_out", "case", "answer"), WORKED, ids=[case["why"] for _, case, _ in WORKED])
def test_worked_by_hand(work_out: Callable[..., Any], case: Any, answer: str) -> None:
    assert work_out(case) == Decimal(answer)


@pytest.mark.parametrize(("work_out", "case"), REFUSED, ids=[f"{w.__name__}: {case['why']}" for w, case in REFUSED])
def test_refused(work_out: Callable[..., Any], case: Any) -> None:
    with pytest.raises(ValueError, match=r"must|have no|has no|means nothing"):
        work_out(case)


# What the mistake is: the code to replace, and what to put there instead.
MISSING = "if missing := [start for start in periods if start not in inside]:"
INSIDE = "for start, price in given if overlaps(delivery, start, start + length)}"
ADDS_UP = "if _together(delivery for delivery, _ in known) == target:"
LEFT = "if _together([target, *(delivery for delivery, _ in others)]) == whole[0]:"
MISTAKES = {
    "every day has 24 hours": [("/ len(periods),", "/ (round(len(periods) / 24) * 24 or len(periods)),")],
    "a missing price is left out": [(MISSING, "if missing := []:"), ("/ len(periods),", "/ (len(inside) or 1),")],
    "a missing price is zero": [(MISSING, "if missing := []:")],
    "a price of zero is missing": [(INSIDE, INSIDE.replace("if ", "if price and "))],
    "prices below zero count as zero": [
        ("exact_sum(inside.values())", "exact_sum(max(p, Decimal(0)) for p in inside.values())")
    ],
    "the last of two prices wins": [("require_once((start for start, _ in given),", "require_once((),")],
    "a price part of the way through is averaged too": [("if len(inside) > len(periods):", "if len(inside) < 0:")],
    "every price given is averaged": [(INSIDE, INSIDE.partition(" if ")[0] + "}")],
    "the end is part of the period": [("start < delivery", "start <= delivery")],
    "only the start of a price has to be inside": [
        ("start, start + length)", "start, start + dt.timedelta(microseconds=1))")
    ],
    "every delivery counts the same": [
        ("return delivery.hours * Fraction(*exact(price))", "return Fraction(*exact(price))")
    ],
    "the right number of hours is enough": [
        (ADDS_UP, "if sum(delivery.hours for delivery, _ in known) == target.hours:"),
        (LEFT, "if target.hours + sum(delivery.hours for delivery, _ in others) == whole[0].hours:"),
    ],
    "overlaps are ignored": [
        ("chain.from_iterable(part.intervals for part in parts)", "{hour for part in parts for hour in part.split(60)}")
    ],
    "the whole is divided by its own hours": [("(left / target.hours,", "(left / whole[0].hours,")],
    "only the first delivery can be the whole": [("in enumerate(known):", "in enumerate(known[:1]):")],
    "every volume counts the same": [("Fraction(*exact(volume)) * Fraction(", "Fraction(")],
    "a volume below zero is allowed": [("if below := sorted(", "if below := [] and sorted(")],
    "no generation has a price of zero": [
        ("if not self.total:", "if self.total is None:"),
        ("self.total = exact_sum(measured.values())", "self.total = exact_sum(measured.values()) or Fraction(1)"),
    ],
    "each volume takes the first price": [
        ("self.priced[starts[bisect_right(starts, start) - 1]]", "self.priced[starts[0]]")
    ],
    "an hour's volume is shared among quarter hours": [("volume_minutes > minutes", "volume_minutes > 60")],
    "the volumes are checked as if they lasted as long as the prices": [
        ("minutes if volume_minutes is None else volume_minutes", "minutes")
    ],
    "the rate's average is weighted too": [
        (
            "average = exact_sum(weighted.priced.values()) / len(weighted.priced)",
            "average = weighted.value / weighted.total",
        )
    ],
    "a rate of an average below zero": [("if average <= 0:", "if average == 0:")],
    "a rate of an average of zero": [
        ("if average <= 0:", "if average < 0:"),
        ("weighted.total / average", "weighted.total / (average or 1)"),
    ],
    "a price for no hours is ignored": [
        ("if not delivery.intervals:", 'if not delivery.intervals and name != "known delivery":')
    ],
}


def failures(rules: ModuleType) -> list[str]:
    """The cases that the rules get wrong. A mistake can make them fail in any way at all, which counts as wrong."""
    wrong = []
    for work_out, case, answer in WORKED:
        try:
            right = work_out(case, rules) == Decimal(answer)
        except Exception:  # noqa: BLE001 (any failure is a wrong answer)
            right = False
        if not right:
            wrong.append(case["why"])
    for work_out, case in REFUSED:
        try:
            work_out(case, rules)
        except ValueError:
            continue
        except Exception as error:  # noqa: BLE001 (refused the wrong way)
            wrong.append(f"{case['why']}: {error!r}")
            continue
        wrong.append(case["why"])
    return wrong


def test_the_rules_as_written_pass() -> None:
    assert failures(prices) == []


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(prices, MISTAKES[mistake], _periods))


each = pytest.mark.parametrize(
    "convention", [EEX_GERMANY, ICE_BRITAIN, OMIP_IBERIA], ids=["EEX Germany", "ICE Britain", "OMIP Iberia"]
)
amounts = st.decimals(-500, 4000, places=2)


@each
@given(data=st.data(), number=st.sampled_from([1, 3, 10]), minutes=st.sampled_from([15, 30, 60]))
def test_the_parts_agree_with_the_whole(convention: Convention, data: st.DataObject, number: int, minutes: int) -> None:
    """Average everything at once, or each part and put them together: the same, however the hours are cut."""
    on = month(2027, number)[-5:]
    base, peak, offpeak = convention.base(on), convention.peak(on), convention.offpeak(on)
    starts = [period.start for period in base.split(minutes)]
    given_prices = dict(
        zip(starts, data.draw(st.lists(amounts, min_size=len(starts), max_size=len(starts))), strict=True)
    )
    whole, day, night = (average_price(part, given_prices.items(), minutes=minutes) for part in (base, peak, offpeak))
    exact = sum(map(Fraction, given_prices.values()), Fraction(0)) / len(starts)
    assert abs(Fraction(whole) - exact) < Fraction(1, 10**20)
    for target, known, answer in (
        (base, [(peak, day), (offpeak, night)], whole),
        (peak, [(base, whole), (offpeak, night)], day),
        (offpeak, [(peak, day), (base, whole)], night),
    ):
        assert abs(implied_price(target, known) - answer) < Decimal("1e-20")


def test_omies_published_averages() -> None:
    """OMIE's prices for four days as it published them, in hours and in quarter hours, and its average of each."""
    seen = json.loads((ROOT / "observations" / "omie.json").read_text(encoding="utf-8"))
    for day, published in seen["days"].items():
        base = OMIP_IBERIA.base([dt.date.fromisoformat(day)])
        rows = [line.split(";") for line in published["file"][1:-1]]
        starts = [period.start for period in base.split(published["minutes"])]
        for zone, column in (("Spain", 5), ("Portugal", 4)):
            given = [(start, Decimal(row[column])) for start, row in zip(starts, rows, strict=True)]
            ours = average_price(base, given, minutes=published["minutes"])
            assert abs(ours - Decimal(published["average"][zone])) <= Decimal("0.005")


def test_every_way_of_giving_up_to_three_deliveries() -> None:
    """With any deliveries inside three hours, the answer is the true price, or none is given."""
    start = dt.datetime(2027, 1, 4, tzinfo=dt.UTC)
    hours = [Interval(start + n * dt.timedelta(hours=1), start + (n + 1) * dt.timedelta(hours=1)) for n in range(3)]
    true = dict(zip(hours, (Fraction(-7), Fraction(60), Fraction(1234, 10)), strict=True))
    deliveries = [
        (Delivery(some), to_decimal(sum((true[hour] for hour in some), Fraction(0)) / len(some)))
        for size in (1, 2, 3)
        for some in combinations(hours, size)
    ]
    answered = 0
    for size in (1, 2, 3):
        for known in combinations_with_replacement(deliveries, size):
            for target, price in deliveries:
                with suppress(ValueError):
                    assert abs(implied_price(target, known) - price) < Decimal("1e-20")
                    answered += 1
    # Alone, 7. In parts: a pair of hours 3 ways, all three by a pair and an hour 3 ways or by hours 1. Each of these
    # also gives any one of its parts from the rest: 6 + 6 + 3.
    assert answered == 7 + 3 + 3 + 1 + 6 + 6 + 3


def test_local_times_that_repeat_are_two_hours() -> None:
    """Python thinks that the two are equal, so a dictionary of them has only one. That is refused."""
    block = ICE_BRITAIN.block([dt.date(2027, 10, 31)], 1, 2)
    first = dt.datetime(2027, 10, 31, 1, tzinfo=ICE_BRITAIN.timezone)
    second = first.replace(fold=1)
    assert first == second
    assert average_price(block, [(first, Decimal(10)), (second, Decimal(30))], minutes=60) == 20
    with pytest.raises(ValueError, match="1 of 2 periods have no price, the first at 2027-10-31 01:00"):
        average_price(block, {first: Decimal(10), second: Decimal(30)}.items(), minutes=60)


@pytest.mark.parametrize("minutes", [15, 30, 60])
@pytest.mark.parametrize("hours", [(1,), (1, 2), (0, 2)], ids=str)
def test_every_set_of_times(hours: tuple[int, ...], minutes: int) -> None:
    """Any prices that start in three hours, on the quarter hour. A second rule says which ones make an average.

    It looks at each quarter hour by itself. Those in the delivery need one price each, and no price may cover a
    quarter hour on both sides of where an unbroken stretch starts or ends.
    """
    midnight, lasts = dt.datetime(2027, 1, 4, tzinfo=dt.UTC), minutes // 15
    inside = {4 * hour + n for hour in hours for n in range(4)}
    asked = Delivery(
        tuple(Interval(midnight + dt.timedelta(hours=h), midnight + dt.timedelta(hours=h + 1)) for h in hours)
    )
    for chosen in range(2**12):
        starts = [n for n in range(12) if chosen >> n & 1]
        covered = [set(range(n, n + lasts)) for n in starts]
        touching = [(n, quarters) for n, quarters in zip(starts, covered, strict=True) if quarters & inside]
        right = all(quarters <= inside for _, quarters in touching)
        right &= sorted(quarter for _, quarters in touching for quarter in quarters) == sorted(inside)
        given_prices = [(midnight + n * dt.timedelta(minutes=15), Decimal(2**n)) for n in starts]
        if right:
            answer = Fraction(sum(2**n for n, _ in touching), len(touching))
            assert average_price(asked, given_prices, minutes=minutes) == to_decimal(answer)
        else:
            with pytest.raises(ValueError, match=r"have no price|must start with a period"):
                average_price(asked, given_prices, minutes=minutes)


def test_the_error_names_the_first_price_that_does_not_fit() -> None:
    block = EEX_GERMANY.block([dt.date(2027, 1, 4)], 8, 9)
    quarters = [(quarter.start, Decimal(80)) for quarter in block.split(15)]
    with pytest.raises(ValueError, match=r"the price at 2027-01-04 07:15:00\+00:00 must start with a period of 60"):
        average_price(block, quarters, minutes=60)


@pytest.mark.parametrize(("work_out", "case", "answer"), WORKED, ids=[case["why"] for _, case, _ in WORKED])
def test_floats_give_the_same_answer_as_a_float(work_out: Callable[..., Any], case: Any, answer: str) -> None:
    got = work_out(case, number=float)
    assert isinstance(got, float)
    assert got == pytest.approx(float(answer), rel=1e-14)


def test_floats_are_rounded_once() -> None:
    # Adding these one at a time as floats gives 0.09999999999999999.
    block = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 18)
    assert average_price(block, [(hour.start, 0.1) for hour in block.split(60)], minutes=60) == 0.1


def test_prices_are_all_decimals_or_none() -> None:
    block = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 9)
    halves = [half.start for half in block.split(30)]
    mixed = zip(halves, [80.5, Decimal(80)], strict=True)
    with pytest.raises(TypeError, match="every price must be a Decimal, or none"):
        average_price(block, mixed, minutes=30)  # type: ignore[arg-type]
    parts = [(EEX_EUROPE.block([dt.date(2027, 1, 4)], n, n + 1), price) for n, price in ((8, 80.5), (9, Decimal(80)))]
    with pytest.raises(TypeError, match="every price must be a Decimal, or none"):
        implied_price(EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 10), parts)  # type: ignore[arg-type]


@pytest.mark.parametrize("kind", ["float64", "float32", "int64", "Float64", "Float32", "Int64", "Int16", "UInt8"])
def test_a_pandas_column(kind: str) -> None:
    hours = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 12)
    parts = [EEX_EUROPE.block([dt.date(2027, 1, 4)], hour, hour + 1) for hour in range(8, 12)]
    index = pd.date_range("2027-01-04 08:00", periods=4, freq="h", tz="Europe/Berlin")
    column = pd.Series([250, 251, 252, 254], index=index).astype(kind)  # the total is more than a UInt8 can hold
    for answer in (
        average_price(hours, column.items(), minutes=60),
        implied_price(hours, zip(parts, (price for _, price in column.items()), strict=True)),
    ):
        assert type(answer) is float
        assert answer == 251.75


def test_a_missing_price_in_a_pandas_column() -> None:
    hours = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 12)
    index = pd.date_range("2027-01-04 08:00", periods=4, freq="h", tz="Europe/Berlin")
    with pytest.raises(ValueError, match="price must be a finite number, not nan"):
        average_price(hours, pd.Series([80, 81, None, 82], index=index).items(), minutes=60)
    for kind in ("Float64", "Int64"):
        with pytest.raises(TypeError, match="price must be a number, not NAType"):
            average_price(hours, pd.Series([80, 81, None, 82], index=index, dtype=kind).items(), minutes=60)


def test_the_error_names_what_is_wrong() -> None:
    """A price and a volume are given together, so the error says which of the two is not a finite number."""
    hours = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 10)
    starts = [dt.datetime(2027, 1, 4, 7, tzinfo=dt.UTC), dt.datetime(2027, 1, 4, 8, tzinfo=dt.UTC)]
    good = list(zip(starts, (80.0, 81.0), strict=True))
    bad = list(zip(starts, (80.0, math.nan), strict=True))
    with pytest.raises(ValueError, match=r"^generation must be a finite number, not nan$"):
        capture_price(hours, good, bad, minutes=60)
    with pytest.raises(ValueError, match=r"^price must be a finite number, not nan$"):
        capture_price(hours, bad, good, minutes=60)
    with pytest.raises(ValueError, match=r"^volume must be a finite number, not inf$"):
        volume_weighted_price(hours, good, [(starts[0], 1.0), (starts[1], math.inf)], minutes=60)


def test_the_answer_does_not_depend_on_your_decimal_settings() -> None:
    case = CASES["implied"][0]
    with localcontext() as mine:
        mine.prec = 5
        assert implied(case) == Decimal(case["price"])


@each
@given(data=st.data(), minutes=st.sampled_from([15, 30, 60]), parts=st.sampled_from([1, 2, 4]))
def test_volumes_weigh_the_prices(convention: Convention, data: st.DataObject, minutes: int, parts: int) -> None:
    """Equal volumes give the plain average; volumes cut finer and added back up give the same price; any scale too."""
    hours = convention.peak([dt.date(2027, 3, 29)])
    finer = max(15, minutes // parts)
    starts = [period.start for period in hours.split(minutes)]
    pieces = [period.start for period in hours.split(finer)]
    given_prices = list(
        zip(starts, data.draw(st.lists(amounts, min_size=len(starts), max_size=len(starts))), strict=True)
    )
    small = st.decimals(0, 50, places=3)
    volumes = list(zip(pieces, data.draw(st.lists(small, min_size=len(pieces), max_size=len(pieces))), strict=True))
    if not any(volume for _, volume in volumes):
        volumes[0] = (volumes[0][0], Decimal(1))
    flat = [(start, Decimal(7)) for start in starts]
    assert volume_weighted_price(hours, given_prices, flat, minutes=minutes) == average_price(
        hours, given_prices, minutes=minutes
    )
    answer = capture_price(hours, given_prices, volumes, minutes=minutes, generation_minutes=finer)
    added = {start: Decimal(0) for start in starts}
    for start, volume in volumes:
        added[max(begin for begin in starts if begin <= start)] += volume
    assert volume_weighted_price(hours, given_prices, added.items(), minutes=minutes) == answer
    scaled = [(start, volume * 1000) for start, volume in volumes]
    assert volume_weighted_price(hours, given_prices, scaled, minutes=minutes, volume_minutes=finer) == answer
    average = average_price(hours, given_prices, minutes=minutes)
    if average > 0:
        rate = capture_rate(hours, given_prices, volumes, minutes=minutes, generation_minutes=finer)
        assert abs(rate * average - answer) < Decimal("1e-20") * max(Decimal(1), abs(answer))


def test_prices_and_volumes_are_all_decimals_or_none() -> None:
    block = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 9)
    eight = [(block.intervals[0].start, Decimal(80))]
    with pytest.raises(TypeError, match="every price and generation must be a Decimal, or none"):
        capture_price(block, eight, [(block.intervals[0].start, 2.0)], minutes=60)  # type: ignore[list-item]


def test_a_pandas_column_of_generation() -> None:
    hours = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
    prices_index = pd.date_range("2027-06-07 11:00", periods=3, freq="h", tz="Europe/Berlin")
    quarters_index = pd.date_range("2027-06-07 11:00", periods=12, freq="15min", tz="Europe/Berlin")
    column = pd.Series([100.0, 60.0, -20.0], index=prices_index)
    solar = pd.Series([0.5] * 4 + [1.25] * 4 + [2.0] * 4, index=quarters_index)
    answer = capture_price(hours, column.items(), solar.items(), minutes=60, generation_minutes=15)
    assert type(answer) is float
    assert answer == pytest.approx(340 / 15, rel=1e-15)


def test_the_first_generation_below_zero_is_named() -> None:
    noon = EEX_GERMANY.block([dt.date(2027, 6, 7)], 11, 14)
    starts = [hour.start for hour in noon.split(60)]
    prices = [(start, 50.0) for start in starts]
    with pytest.raises(ValueError, match=re.escape(str(starts[1]))):
        capture_price(noon, prices, [(starts[2], -1.0), (starts[1], -1.0), (starts[0], 1.0)], minutes=60)

"""The hours a contract covers: cases worked out by hand, planted mistakes, and a second way of counting."""

import csv
import datetime as dt
import json
from collections.abc import Callable, Iterable
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities import _delivery
from commodities.power import delivery
from commodities.power.delivery import (
    EEX_EUROPE,
    EEX_GERMANY,
    ICE_BRITAIN,
    OMIP_IBERIA,
    Convention,
    Delivery,
    Interval,
    days,
    efa_block,
    month,
    quarter,
    summer,
    week,
    weekend,
    winter,
    year,
)
from commodities.power.gb import SettlementPeriod, settlement_periods

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "power_delivery.json").read_text(encoding="utf-8"))
QUARTER_HOUR = dt.timedelta(minutes=15)
Days = Iterable[dt.date]


def which_days(case: Any, rules: ModuleType) -> Days:
    kind, *given = case["days"]
    if kind == "list":
        return [dt.date.fromisoformat(day) for day in given]
    if kind == "weekdays":
        return [day for day in rules.days(*map(dt.date.fromisoformat, given)) if day.weekday() < 5]
    if kind == "days":
        given = map(dt.date.fromisoformat, given)
    listed: Days = getattr(rules, kind)(*given)
    return listed


def work_out(case: Any, rules: ModuleType = delivery) -> Any:
    shape, *given = case["shape"]
    on = which_days(case, rules)
    if shape == "efa_block":
        return rules.efa_block(on, *given)
    convention = {
        "EEX Europe": rules.EEX_EUROPE,
        "EEX Germany": rules.EEX_GERMANY,
        "ICE Britain": rules.ICE_BRITAIN,
        "OMIP Iberia": rules.OMIP_IBERIA,
    }[case["contract"]]
    return getattr(convention, shape)(on, *given)


def is_right(case: Any, rules: ModuleType = delivery) -> bool:
    answer = work_out(case, rules)
    right: bool = answer.hours == case["hours"]
    if "mwh" in case:
        right &= answer.mwh(Decimal(case["mw"])) == Decimal(case["mwh"])
    if "start" in case:
        right &= answer.start == dt.datetime.fromisoformat(case["start"])
        right &= answer.end == dt.datetime.fromisoformat(case["end"])
    if "periods" in case:
        right &= len(answer.split(case["periods"]["minutes"])) == case["periods"]["count"]
    if "settlement_periods" in case:
        given = case["settlement_periods"]
        periods = [SettlementPeriod.containing(half_hour.start) for half_hour in answer.split(30)]
        first, last = ([p.settlement_date.isoformat(), p.number] for p in (periods[0], periods[-1]))
        right &= (len(periods), first, last) == (given["count"], given["first"], given["last"])
    return right


@pytest.mark.parametrize("case", CASES["delivery"], ids=lambda case: case["why"])
def test_delivery(case: Any) -> None:
    assert is_right(case)


def overlap_is_right(case: Any, rules: ModuleType = delivery) -> bool:
    one, other = work_out(case["one"], rules), work_out(case["other"], rules)
    shared = one.overlap(other)
    if shared != other.overlap(one) or shared.hours != case["hours"]:
        return False
    return "start" not in case or (shared.start, shared.end) == tuple(at(case[end]) for end in ("start", "end"))


@pytest.mark.parametrize("case", CASES["overlap"], ids=lambda case: case["why"])
def test_overlap(case: Any) -> None:
    assert overlap_is_right(case)


@pytest.mark.parametrize("case", CASES["delivery_refused"], ids=lambda case: case["why"])
def test_refused(case: Any) -> None:
    with pytest.raises(ValueError, match=r"must be|must appear once|not inside|before the first|Invalid week"):
        work_out(case)


# What the mistake is: the code to replace, and what to put there instead.
MISTAKES = {
    "every day has 24 hours": [
        (
            "return sum((end - start for start, end in self.intervals), dt.timedelta(0)) // HOUR",
            "return sum(round((end - start) / HOUR / 4) * 4 for start, end in self.intervals)",
        )
    ],
    "a British day starts at midnight": [("day_starts=23", "day_starts=0")],
    "a British day is named after the evening it starts": [
        ("evening_before = 1 if self.day_starts else 0", "evening_before = 0")
    ],
    "British peak in German hours": [("peak_hours=(7, 19)", "peak_hours=(8, 20)")],
    "German peak in British hours": [
        ('"Europe/Berlin"), day_starts=0, peak_hours=(8, 20)', '"Europe/Berlin"), day_starts=0, peak_hours=(7, 19)')
    ],
    "Iberian peak in Portuguese hours": [
        ('"Europe/Madrid"), day_starts=0, peak_hours=(8, 20)', '"Europe/Madrid"), day_starts=0, peak_hours=(7, 19)')
    ],
    "Iberian hours on the Portuguese clock": [('ZoneInfo("Europe/Madrid")', 'ZoneInfo("Europe/Lisbon")')],
    "Iberian hours in UTC": [('ZoneInfo("Europe/Madrid")', 'ZoneInfo("UTC")')],
    "an overlap runs from the first start": [("max(ours[-1].start,", "min(ours[-1].start,")],
    "an overlap runs to the last end": [("min(ours[-1].end,", "max(ours[-1].end,")],
    "only the first piece in each interval overlaps": [
        ("(ours if ours[-1].end == end else theirs).pop()", "ours.pop(), theirs.pop()")
    ],
    "peak on Saturdays": [("day.weekday() < 5", "day.weekday() < 6")],
    "no peak on Fridays": [("day.weekday() < 5", "day.weekday() < 4")],
    "German hours in British time": [('ZoneInfo("Europe/Berlin")', 'ZoneInfo("Europe/London")')],
    "British hours in UTC": [('ZoneInfo("Europe/London")', 'ZoneInfo("UTC")')],
    "winter is named after the year it ends": [("return _months(year, 10, 6)", "return _months(year - 1, 10, 6)")],
    "summer starts in May": [("return _months(year, 4, 6)", "return _months(year, 5, 6)")],
    "quarters start a month late": [('"quarter") - 2', '"quarter") - 1')],
    "weeks start on Sunday": [("monday, monday + 6 * DAY", "monday - DAY, monday + 5 * DAY")],
    "week 1 is the one with 1 January": [
        ("dt.date.fromisocalendar(year, number, 1)", "dt.date(year, 1, 1) + dt.timedelta(weeks=number - 1)")
    ],
    "a weekend is Friday and Saturday": [("week(year, number)[5:]", "week(year, number)[4:6]")],
    "a repeated day is ignored": [
        ('    require_once(listed, "day")\n    return sorted(listed)', "    return sorted(set(listed))")
    ],
    "EFA block 1 starts at midnight": [("ICE_BRITAIN.day_starts + 4 * (number - 1)", "24 + 4 * (number - 1)")],
    "off-peak is only the nights": [
        ("(self.base(on), self.peak(on))", "(self.base(d for d in on if d.weekday() < 5), self.peak(on))")
    ],
}


def failures(rules: ModuleType) -> list[str]:
    wrong = []
    worked = [(is_right, case) for case in CASES["delivery"]] + [(overlap_is_right, case) for case in CASES["overlap"]]
    for check, case in worked:
        try:
            right = check(case, rules)
        except ValueError:
            right = False
        if not right:
            wrong.append(case["why"])
    for case in CASES["delivery_refused"]:
        with suppress(ValueError):
            work_out(case, rules)
            wrong.append(case["why"])
    return wrong


def test_the_rules_as_written_pass() -> None:
    assert failures(delivery) == []


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(delivery, MISTAKES[mistake], _delivery))


each = pytest.mark.parametrize(
    "convention", [EEX_GERMANY, ICE_BRITAIN, OMIP_IBERIA], ids=["EEX Germany", "ICE Britain", "OMIP Iberia"]
)
some_days = st.sets(
    st.one_of(
        st.dates(dt.date(2024, 1, 1), dt.date(2030, 12, 31)),
        st.sampled_from([dt.date(2027, 3, 27) + n * dt.timedelta(days=1) for n in range(3)]),
        st.sampled_from([dt.date(2027, 10, 30) + n * dt.timedelta(days=1) for n in range(3)]),
    ),
    min_size=1,
    max_size=3,
)


def walk(convention: Convention, on: set[dt.date]) -> list[tuple[dt.datetime, dt.date, int]]:
    """Every quarter hour of these delivery days: when it starts, its day, and the hour the local clock shows."""
    found = set()
    for day in on:
        start = dt.datetime.combine(day, dt.time(0), dt.UTC) - dt.timedelta(hours=30)
        for n in range(72 * 4):
            time = start + n * QUARTER_HOUR
            local = time.astimezone(convention.timezone)
            late = convention is ICE_BRITAIN and local.hour == 23
            named = local.date() + dt.timedelta(days=1 if late else 0)
            if named in on:
                found.add((time, named, local.hour))
    return sorted(found)


def by_the_clock(convention: Convention, on: set[dt.date], *, peak: bool | None) -> list[dt.datetime]:
    """Read the local clock at every quarter hour around these days: a second way of counting."""
    first, last = (7, 19) if convention is ICE_BRITAIN else (8, 20)
    return [
        time
        for time, day, hour in walk(convention, on)
        if peak in {None, day.isoweekday() <= 5 and first <= hour < last}
    ]


@each
@given(on=some_days)
def test_the_same_hours_as_reading_the_clock(convention: Convention, on: set[dt.date]) -> None:
    for answer, peak in ((convention.base(on), None), (convention.peak(on), True), (convention.offpeak(on), False)):
        quarters = answer.split(15)
        assert [quarter.start for quarter in quarters] == by_the_clock(convention, on, peak=peak)
        assert answer.hours * 4 == len(quarters)
        assert len(answer.split(30)) == answer.hours * 2
        assert len(answer.split(60)) == answer.hours
        # Unbroken stretches, in order, that never touch.
        assert all(one.end < two.start for one, two in zip(answer.intervals, answer.intervals[1:], strict=False))


@each
def test_every_block_is_the_same_as_reading_the_clock(convention: Convention) -> None:
    """Every first and last hour that a block can have, around both clock changes and on an ordinary day."""
    hours = [*range(24)] if convention.day_starts == 0 else [23, *range(23)]
    for changes in (dt.date(2027, 3, 28), dt.date(2027, 10, 31), dt.date(2027, 1, 4)):
        on = {changes + n * dt.timedelta(days=1) for n in (-1, 0, 1)}
        walked = walk(convention, on)
        for first in range(24):
            for last in range(first + 1, 25):
                wanted = hours[first:last]
                end = hours[last] if last < 24 else hours[0]
                answer = convention.block(on, hours[first], end)
                assert [q.start for q in answer.split(15)] == [time for time, _, hour in walked if hour in wanted]


def together(convention: Convention, parts: Iterable[Days], shape: str) -> list[Any]:
    return [piece for part in parts for piece in getattr(convention, shape)(part).split(15)]


@each
@pytest.mark.parametrize("shape", ["base", "peak", "offpeak"])
def test_long_contracts_are_the_sum_of_short_ones(convention: Convention, shape: str) -> None:
    for y in range(2026, 2029):
        quarters = [quarter(y, n) for n in range(1, 5)]
        months = [month(y, n) for n in range(1, 13)]
        wholes: list[tuple[Days, list[Any]]] = [(year(y), quarters), (year(y), months)]
        wholes += [(quarters[n], months[3 * n : 3 * n + 3]) for n in range(4)]
        wholes += [(summer(y), quarters[1:3]), (winter(y), [quarters[3], quarter(y + 1, 1)])]
        wholes += [(week(y, 13), [week(y, 13)[:5], weekend(y, 13)])]
        for whole, parts in wholes:
            assert list(getattr(convention, shape)(whole).split(15)) == together(convention, parts, shape)


def test_the_six_efa_blocks_make_a_day_and_three_of_them_make_peak() -> None:
    for day in (*week(2027, 12), *week(2027, 43)):
        blocks = [efa_block([day], number) for number in range(1, 7)]
        assert [p for block in blocks for p in block.split(30)] == list(ICE_BRITAIN.base([day]).split(30))
        if day.weekday() < 5:
            assert [p for block in blocks[2:5] for p in block.split(30)] == list(ICE_BRITAIN.peak([day]).split(30))


def test_british_contracts_are_made_of_settlement_periods() -> None:
    """Every half hour of a contract is one settlement period, and a year and an hour on each side holds them all."""
    for half_hours in (ICE_BRITAIN.base(year(2027)).split(30), ICE_BRITAIN.peak(year(2027)).split(30)):
        periods = [SettlementPeriod.containing(half_hour.start) for half_hour in half_hours]
        assert [(p.start, p.end) for p in periods] == [tuple(half_hour) for half_hour in half_hours]
        assert len(set(periods)) == len(periods)
    contract = {SettlementPeriod.containing(p.start) for p in ICE_BRITAIN.base(year(2027)).split(30)}
    settled = {period for day in year(2027) for period in settlement_periods(day)}
    assert sorted((p.settlement_date.isoformat(), p.number) for p in contract ^ settled) == [
        ("2026-12-31", 47),
        ("2026-12-31", 48),
        ("2027-12-31", 47),
        ("2027-12-31", 48),
    ]


@given(*[st.sets(st.integers(0, 40))] * 2)
def test_an_overlap_is_the_hours_in_both(one: set[int], other: set[int]) -> None:
    first = dt.datetime(2027, 3, 28, tzinfo=dt.UTC)

    def delivered(hours: set[int]) -> Delivery:
        starts = [first + dt.timedelta(hours=hour) for hour in sorted(hours)]
        return Delivery(tuple(Interval(start, start + dt.timedelta(hours=1)) for start in starts))

    assert delivered(one).overlap(delivered(other)) == delivered(one & other)


def test_an_overlap_of_part_of_an_hour_is_refused() -> None:
    on_the_hour = Delivery((Interval(at("2027-01-04T07:00Z"), at("2027-01-04T09:00Z")),))
    half_past = Delivery((Interval(at("2027-01-04T07:30Z"), at("2027-01-04T08:30Z")),))
    assert on_the_hour.overlap(half_past).hours == 1
    later = Delivery((Interval(at("2027-01-04T08:30Z"), at("2027-01-04T10:30Z")),))
    with pytest.raises(ValueError, match="must be a whole number of hours"):
        on_the_hour.overlap(later)


def test_the_repeated_hour_is_two_different_hours() -> None:
    quarters = EEX_GERMANY.base([dt.date(2027, 10, 31)]).split(15)
    local = [quarter.start.astimezone(EEX_GERMANY.timezone) for quarter in quarters]
    twos = [time for time in local if time.hour == 2]
    assert [f"{time:%H:%M %Z}" for time in twos] == [f"02:{m:02} {z}" for z in ("CEST", "CET") for m in (0, 15, 30, 45)]


def test_energy_keeps_the_kind_of_number() -> None:
    contract = EEX_GERMANY.base(month(2027, 3))
    assert repr(contract.mwh(Decimal("0.1"))) == "Decimal('74.3')"
    assert contract.mwh(2.5) == 1857.5
    with pytest.raises(ValueError, match="finite"):
        contract.mwh(Decimal("NaN"))
    with pytest.raises(TypeError, match="mw must be a number"):
        contract.mwh(True)  # noqa: FBT003


def test_no_hours_have_no_start_or_end() -> None:
    nothing = EEX_GERMANY.peak(weekend(2027, 1))
    assert (nothing, nothing.hours, nothing.split(15)) == (Delivery(()), 0, ())
    assert EEX_GERMANY.base([]).hours == 0
    for end in ("start", "end"):
        with pytest.raises(ValueError, match="no delivery hours"):
            getattr(nothing, end)


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)


NINE, TEN, ELEVEN = (at(f"2027-01-04T{hour:02}:00Z") for hour in (9, 10, 11))


def test_a_delivery_of_your_own() -> None:
    """Any timezone, any iterable of pairs, and pieces that touch become one."""
    berlin = Interval(at("2027-01-04T10:00+01:00"), at("2027-01-04T11:00+01:00"))
    mine = Delivery((berlin, Interval(TEN, ELEVEN)))
    assert mine == Delivery((Interval(NINE, ELEVEN),))
    assert (mine.intervals, mine.start.tzinfo, mine.hours) == (((NINE, ELEVEN),), dt.UTC, 2)
    peak = EEX_GERMANY.peak(month(2027, 3))
    assert Delivery(peak.intervals) == peak


@pytest.mark.parametrize(
    ("intervals", "why"),
    [
        ([(NINE, TEN), (NINE, TEN)], "must not start before"),
        ([(NINE, ELEVEN), (TEN, ELEVEN)], "must not start before"),
        ([(TEN, ELEVEN), (NINE, TEN)], "must not start before"),
        ([(TEN, NINE)], "whole number of hours"),
        ([(NINE, NINE)], "whole number of hours"),
        ([(NINE, NINE + 2 * QUARTER_HOUR)], "whole number of hours"),
        ([(NINE, TEN + QUARTER_HOUR)], "whole number of hours"),
        ([(NINE.replace(tzinfo=None), TEN)], "no timezone"),
        ([(dt.datetime(2027, 3, 28, 2, tzinfo=EEX_GERMANY.timezone), at("2027-03-28T04:00Z"))], "never happened"),
    ],
)
def test_a_delivery_that_makes_no_sense_is_refused(intervals: Any, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        Delivery(tuple(Interval(*pair) for pair in intervals))


def test_three_times_are_not_a_start_and_an_end() -> None:
    with pytest.raises(ValueError, match="zip"):
        Delivery(((NINE, TEN, ELEVEN),))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("day_starts", "peak_hours"),
    [(6, (8, 20)), (24, (8, 20)), (-1, (8, 20)), (0, (20, 8)), (23, (20, 24)), (0, (8, 25))],
)
def test_a_convention_that_makes_no_sense_is_refused(day_starts: int, peak_hours: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match=r"must be|not inside"):
        Convention("mine", EEX_GERMANY.timezone, day_starts, peak_hours)


@pytest.mark.parametrize("minutes", [0, 5, 45, 120, -15])
def test_other_period_lengths_are_refused(minutes: int) -> None:
    with pytest.raises(ValueError, match="15, 30 or 60"):
        EEX_GERMANY.base(month(2027, 1)).split(minutes)


@pytest.mark.parametrize(
    "wrong",
    [
        lambda: month("2027", 1),  # type: ignore[arg-type]
        lambda: month(2027, 1.0),  # type: ignore[arg-type]
        lambda: quarter(2027, True),  # noqa: FBT003
        lambda: week(2027, "1"),  # type: ignore[arg-type]
        lambda: year(2027.0),  # type: ignore[arg-type]
        lambda: days(dt.datetime(2027, 1, 1, tzinfo=dt.UTC), dt.date(2027, 1, 2)),
        lambda: days(dt.date(2027, 1, 1), "2027-01-02"),  # type: ignore[arg-type]
        lambda: EEX_GERMANY.base([dt.datetime(2027, 1, 1, tzinfo=dt.UTC)]),
        lambda: EEX_GERMANY.peak(["2027-01-01"]),  # type: ignore[list-item]
        lambda: EEX_GERMANY.block(month(2027, 1), 8.5, 20),  # type: ignore[arg-type]
        lambda: efa_block(month(2027, 1), "1"),  # type: ignore[arg-type]
        lambda: EEX_GERMANY.base(month(2027, 1)).split(15.0),  # type: ignore[arg-type]
        lambda: Delivery((Interval(dt.date(2027, 1, 1), dt.date(2027, 1, 2)),)),  # type: ignore[arg-type]
        lambda: Convention("mine", "Europe/Berlin", 0, (8, 20)),  # type: ignore[arg-type]
        lambda: Convention("mine", EEX_GERMANY.timezone, 0.0, (8, 20)),  # type: ignore[arg-type]
        lambda: Convention("mine", EEX_GERMANY.timezone, 0, (8.0, 20)),  # type: ignore[arg-type]
    ],
)
def test_the_wrong_kind_of_value_is_refused(wrong: Callable[[], object]) -> None:
    with pytest.raises(TypeError, match="must be a"):
        wrong()


def test_published_days_when_the_clocks_changed() -> None:
    seen = json.loads((ROOT / "observations" / "power_delivery.json").read_text(encoding="utf-8"))
    for day, starts in seen["germany"]["days"].items():
        quarters = EEX_GERMANY.base([dt.date.fromisoformat(day)]).split(15)
        assert [quarter.start for quarter in quarters] == [dt.datetime.fromisoformat(start) for start in starts]
    for day, blocks in seen["britain"]["days"].items():
        for number, (start, end) in enumerate(blocks, 1):
            block = efa_block([dt.date.fromisoformat(day)], number)
            assert (block.start, block.end) == (dt.datetime.fromisoformat(start), dt.datetime.fromisoformat(end))


@pytest.mark.parametrize("shape", ["base", "peak", "offpeak"])
def test_both_contracts_cover_the_same_hours(shape: str) -> None:
    """Since 1996 the clocks have changed at the same moment in both, so midnight in Berlin is 23:00 in London."""
    for y in range(1996, 2032):
        assert getattr(EEX_GERMANY, shape)(year(y)) == getattr(ICE_BRITAIN, shape)(year(y))


@pytest.mark.parametrize("shape", ["base", "peak", "offpeak"])
def test_omip_and_eex_cover_the_same_hours(shape: str) -> None:
    """Spain and Germany have changed their clocks together since 1980. EEX's Spanish peak is another thing."""
    for y in range(1980, 2032):
        assert getattr(OMIP_IBERIA, shape)(year(y)) == getattr(EEX_EUROPE, shape)(year(y))


def test_published_iberian_days() -> None:
    """OMIE numbers its periods from 00:00 in Spain, and has as many as the day has hours or quarter hours."""
    seen = json.loads((ROOT / "observations" / "omie.json").read_text(encoding="utf-8"))
    for day, published in seen["days"].items():
        rows = [line.split(";") for line in published["file"][1:-1]]
        base = OMIP_IBERIA.base([dt.date.fromisoformat(day)])
        assert len(base.split(published["minutes"])) == len(rows) == int(rows[-1][3])
        assert base.start == dt.datetime.fromisoformat(published["first_period_starts"])


def test_the_spreadsheet_of_hours() -> None:
    text = (ROOT / "vectors" / "power_delivery_hours.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 2 * 6 * 19
    for row in rows:
        start, end = (dt.datetime.fromisoformat(row[name]) for name in ("start_utc", "end_utc"))
        assert (end - start) / dt.timedelta(hours=1) == int(row["base_hours"])
        assert int(row["base_hours"]) == int(row["peak_hours"]) + int(row["offpeak_hours"])

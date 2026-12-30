"""Gas contracts and units: cases worked out by hand, planted mistakes, and published gas days."""

import csv
import datetime as dt
import json
from collections.abc import Callable, Iterable
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities import _delivery
from commodities.gas import delivery, units
from commodities.gas.delivery import NBP, THE, TTF, Hub, month, summer, winter, year
from commodities.gas.gb import GasDay, therms_to_mwh
from commodities.gas.units import (
    eur_per_mwh_to_usd_per_mmbtu,
    gross_to_net_efficiency,
    mmbtu_to_mwh,
    mwh_to_mmbtu,
    net_to_gross_efficiency,
    usd_per_mmbtu_to_eur_per_mwh,
)
from commodities.power.delivery import EEX_EUROPE

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "gas.json").read_text(encoding="utf-8"))
HUBS = [TTF, THE, NBP]
date, instant = dt.date.fromisoformat, dt.datetime.fromisoformat


def which_days(case: Any, rules: ModuleType) -> Iterable[dt.date]:
    kind, *given = case["days"]
    if kind == "list":
        return [date(day) for day in given]
    listed: Iterable[dt.date] = getattr(rules, kind)(*(map(date, given) if kind == "days" else given))
    return listed


def delivery_is_right(case: Any, rules: ModuleType) -> bool:
    answer = getattr(rules, case["hub"]).delivery(which_days(case, rules))
    right: bool = answer.hours == case["hours"]
    if "mwh" in case:
        right &= answer.mwh(Decimal(case["mw"])) == Decimal(case["mwh"])
    if "start" in case:
        right &= (answer.start, answer.end) == (instant(case["start"]), instant(case["end"]))
    return right


def day_is_right(case: Any, rules: ModuleType) -> bool:
    right: bool = getattr(rules, case["hub"]).day(instant(case["instant"])) == date(case["date"])
    return right


def amount_is_right(case: Any, rules: ModuleType) -> bool:
    mmbtu, mwh = Decimal(case["mmbtu"]), Decimal(case["mwh"])
    right: bool = rules.mmbtu_to_mwh(mmbtu) == mwh and rules.mwh_to_mmbtu(mwh) == mmbtu
    return right and rules.mmbtu_to_mwh(float(mmbtu)) == pytest.approx(float(mwh))


def price_is_right(name: str) -> Callable[[Any, ModuleType], bool]:
    def check(case: Any, rules: ModuleType) -> bool:
        price, rate, answer = (Decimal(case[key]) for key in ("price", "usd_per_eur", "answer"))
        convert = getattr(rules, name)
        right: bool = abs(convert(price, usd_per_eur=rate) - answer) <= Decimal(case["within"])
        return right and convert(float(price), usd_per_eur=float(rate)) == pytest.approx(float(answer), rel=1e-9)

    return check


def efficiency_is_right(case: Any, rules: ModuleType) -> bool:
    net, ratio, gross = (Decimal(case[key]) for key in ("net", "net_per_gross", "gross"))
    right: bool = rules.net_to_gross_efficiency(net, net_per_gross=ratio) == gross
    right &= rules.gross_to_net_efficiency(gross, net_per_gross=ratio) == net
    back = rules.gross_to_net_efficiency(float(gross), net_per_gross=float(ratio))
    return right and back == pytest.approx(float(net))


DELIVERY: dict[str, Callable[[Any, ModuleType], bool]] = {"gas_delivery": delivery_is_right, "hub_day": day_is_right}
UNITS: dict[str, Callable[[Any, ModuleType], bool]] = {
    "mmbtu_to_mwh": amount_is_right,
    "usd_per_mmbtu_to_eur_per_mwh": price_is_right("usd_per_mmbtu_to_eur_per_mwh"),
    "eur_per_mwh_to_usd_per_mmbtu": price_is_right("eur_per_mwh_to_usd_per_mmbtu"),
    "net_to_gross_efficiency": efficiency_is_right,
}


def spoiled_price(name: str) -> Callable[[Any, ModuleType], object]:
    return lambda case, rules: getattr(rules, name)(Decimal(10), usd_per_eur=Decimal(case["usd_per_eur"]))


def spoiled_efficiency(name: str) -> Callable[[Any, ModuleType], object]:
    return lambda case, rules: getattr(rules, name)(
        Decimal(case["efficiency"]), net_per_gross=Decimal(case["net_per_gross"])
    )


# What to call for each list of refused cases, and what the error must say: a case must be refused for its own reason.
DELIVERY_REFUSED: list[tuple[str, Callable[[Any, ModuleType], object], str]] = [
    (
        "gas_delivery_refused",
        lambda case, rules: getattr(rules, case["hub"]).delivery(which_days(case, rules)),
        r"are not covered at|each day must appear once",
    ),
    (
        "hub_day_refused",
        lambda case, rules: getattr(rules, case["hub"]).day(instant(case["instant"])),
        "are not covered at",
    ),
]
ABOUT_EFFICIENCY = "must be above zero|the gross heat"
UNITS_REFUSED: list[tuple[str, Callable[[Any, ModuleType], object], str]] = [
    ("exchange_rate_refused", spoiled_price("usd_per_mmbtu_to_eur_per_mwh"), "usd_per_eur must be above zero"),
    ("exchange_rate_refused", spoiled_price("eur_per_mwh_to_usd_per_mmbtu"), "usd_per_eur must be above zero"),
    ("net_to_gross_efficiency_refused", spoiled_efficiency("net_to_gross_efficiency"), ABOUT_EFFICIENCY),
    ("gross_to_net_efficiency_refused", spoiled_efficiency("gross_to_net_efficiency"), ABOUT_EFFICIENCY),
]


@pytest.mark.parametrize(
    ("check", "case", "rules"),
    [
        pytest.param(check, case, rules, id=f"{name}: {case['why']}")
        for checks, rules in ((DELIVERY, delivery), (UNITS, units))
        for name, check in checks.items()
        for case in CASES[name]
    ],
)
def test_the_cases(check: Callable[[Any, ModuleType], bool], case: Any, rules: ModuleType) -> None:
    assert check(case, rules)


@pytest.mark.parametrize(
    ("call", "case", "rules", "reason"),
    [
        pytest.param(call, case, rules, reason, id=f"{name}: {case['why']}")
        for refused, rules in ((DELIVERY_REFUSED, delivery), (UNITS_REFUSED, units))
        for name, call, reason in refused
        for case in CASES[name]
    ],
)
def test_the_cases_refused(
    call: Callable[[Any, ModuleType], object], case: Any, rules: ModuleType, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        call(case, rules)


def test_every_list_of_cases_is_used() -> None:
    used = {*DELIVERY, *UNITS, *(name for name, *_ in [*DELIVERY_REFUSED, *UNITS_REFUSED])}
    assert used == CASES.keys() - {"about", "clock_changes", "sources"}


def failures(
    rules: ModuleType,
    checks: dict[str, Callable[[Any, ModuleType], bool]],
    refused: list[tuple[str, Callable[[Any, ModuleType], object], str]],
) -> list[str]:
    """The cases that a version of the rules gets wrong."""
    wrong = []
    for name, check in checks.items():
        for case in CASES[name]:
            try:
                right = check(case, rules)
            except ValueError:
                right = False
            if not right:
                wrong.append(case["why"])
    for name, call, _ in refused:
        for case in CASES[name]:
            with suppress(ValueError):
                call(case, rules)
                wrong.append(case["why"])
    return wrong


# What the mistake is: the code to replace, and what to put there instead.
TTF_CLOCK, THE_CLOCK = 'ZoneInfo("Europe/Amsterdam")', 'ZoneInfo("Europe/Berlin")'
DELIVERY_MISTAKES = {
    "TTF days start at midnight, as power days do": [(f"{TTF_CLOCK}, day_starts=6", f"{TTF_CLOCK}, day_starts=0")],
    "TTF days start at 05:00, as British ones do": [(f"{TTF_CLOCK}, day_starts=6", f"{TTF_CLOCK}, day_starts=5")],
    "TTF days start at 06:00 UTC": [(TTF_CLOCK, 'ZoneInfo("UTC")')],
    "TTF days start at 05:00 UTC, all year": [
        (f"{TTF_CLOCK}, day_starts=6", 'ZoneInfo("UTC"), day_starts=5'),
    ],
    "German days start at 06:00 British time": [(THE_CLOCK, 'ZoneInfo("Europe/London")')],
    "British days start at 06:00, as they did until 2015": [("day_starts=gb.STARTS_AT.hour", "day_starts=6")],
    "a gas day is named after the date it ends": [
        ("(self._start(day), self._start(day + DAY))", "(self._start(day - DAY), self._start(day))")
    ],
    "every gas day is 24 hours long": [
        ("(self._start(day), self._start(day + DAY))", "(self._start(day), self._start(day) + DAY)")
    ],
    "the early hours belong to the new date": [
        ("local.date() if local.hour >= self.day_starts else local.date() - DAY", "local.date()")
    ],
    "the hour is read in UTC": [(".astimezone(self.timezone)", ".astimezone(dt.UTC)")],
    "the first instant of a gas day belongs to the last one": [
        ("local.hour >= self.day_starts", "local.hour > self.day_starts")
    ],
    "days before the rule are let in": [("if day < self.first_day:", "if False:")],
    "only the last day is checked": [("self._require_covered(listed[0])", "self._require_covered(listed[-1])")],
    "the EU rule starts with the British one": [("dt.date(2015, 11, 1)", "dt.date(2015, 10, 1)")],
    "a repeated day is ignored": [
        ('    require_once(listed, "day")\n    return sorted(listed)', "    return sorted(set(listed))")
    ],
}
UNITS_MISTAKES = {
    "an MMBtu is a therm": [('"0.2930710701593"', '"0.02930710701593"')],
    "an MMBtu is a hundred therms": [('"0.2930710701593"', '"2.930710701593"')],
    "the exchange rate upside down": [
        ("return usd_per_eur * MWH_PER_MMBTU if", "return 1 / usd_per_eur * MWH_PER_MMBTU if")
    ],
    "the exchange rate upside down, for floats": [
        ("else usd_per_eur * float(MWH_PER_MMBTU)", "else 1 / usd_per_eur * float(MWH_PER_MMBTU)")
    ],
    "the exchange rate left out": [("return usd_per_eur * MWH_PER_MMBTU if", "return MWH_PER_MMBTU if")],
    "euros multiplied, not divided": [
        ("return price / _usd_per_mmbtu(price", "return price * _usd_per_mmbtu(price"),
    ],
    "0.293071, as traders write it": [('"0.2930710701593"', '"0.293071"')],
    "the net number used as it is": [("= efficiency * net_per_gross", "= efficiency")],
    "net and gross the wrong way round": [("= efficiency * net_per_gross", "= efficiency / net_per_gross")],
    "a percentage is let in": [("if gross > 1:", "if False:")],
    "a boiler above 100% of the net heat is refused": [("if gross > 1:", "if gross > 1 or efficiency > 1:")],
    "a ratio upside down is let in": [("if net_per_gross > 1:", "if False:")],
}


def test_the_rules_as_written_pass() -> None:
    assert failures(delivery, DELIVERY, DELIVERY_REFUSED) == []
    assert failures(units, UNITS, UNITS_REFUSED) == []


@pytest.mark.parametrize("mistake", DELIVERY_MISTAKES)
def test_each_mistake_in_the_hours_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    rules = planted(delivery, DELIVERY_MISTAKES[mistake], _delivery)
    assert failures(rules, DELIVERY, DELIVERY_REFUSED)


@pytest.mark.parametrize("mistake", UNITS_MISTAKES)
def test_each_mistake_in_the_units_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(units, UNITS_MISTAKES[mistake]), UNITS, UNITS_REFUSED)


def test_the_british_hub_has_the_british_gas_days() -> None:
    for day in (*month(2027, 3), *month(2027, 10)):
        ours = NBP.delivery([day])
        assert (ours.start, ours.end, ours.hours) == (GasDay(day).start, GasDay(day).end, GasDay(day).hours)
        for time in (ours.start, ours.end - dt.timedelta(seconds=1), ours.end):
            assert NBP.day(time) == GasDay.containing(time).date


def test_every_hub_has_the_same_hours() -> None:
    """Britain is an hour behind, and the clocks have changed at the same moment in all three since 1996."""
    for y in range(2016, 2032):
        assert TTF.delivery(year(y)) == THE.delivery(year(y)) == NBP.delivery(year(y))


def test_gas_months_have_as_many_hours_as_power_months_and_single_days_do_not() -> None:
    for y in range(2016, 2032):
        for m in range(1, 13):
            assert TTF.delivery(month(y, m)).hours == EEX_EUROPE.base(month(y, m)).hours
        differ = [day for day in year(y) if TTF.delivery([day]).hours != EEX_EUROPE.base([day]).hours]
        assert [day.weekday() for day in differ] == [5, 6, 5, 6]  # the Saturday and Sunday of each clock change


def test_long_contracts_are_the_sum_of_short_ones() -> None:
    for hub in HUBS:
        for y in range(2026, 2029):
            whole = [hour for m in range(1, 13) for hour in hub.delivery(month(y, m)).split(60)]
            assert whole == list(hub.delivery(year(y)).split(60))
            gas_year = hub.delivery(winter(y) + summer(y + 1))
            assert (len(gas_year.intervals), gas_year.start.month, gas_year.end.month) == (1, 10, 10)


def test_no_days_have_no_hours() -> None:
    assert TTF.delivery([]).hours == 0


@given(
    st.sampled_from(["Europe/Amsterdam", "Europe/London", "America/Chicago", "Asia/Tokyo"]),
    st.integers(0, 23),
    st.dates(dt.date(2016, 1, 1), dt.date(2030, 12, 30)),
)
def test_a_hub_of_your_own(timezone: str, day_starts: int, day: dt.date) -> None:
    """Whatever the clock and hour, a gas day holds its first and last second, and the next one starts as it ends."""
    mine = Hub("mine", ZoneInfo(timezone), day_starts, first_day=dt.date(2016, 1, 1))
    delivery = mine.delivery([day])
    assert [mine.day(time) for time in (delivery.start, delivery.end - dt.timedelta(seconds=1))] == [day, day]
    assert mine.day(delivery.end) == day + dt.timedelta(days=1)
    assert mine.delivery([day + dt.timedelta(days=1)]).start == delivery.end


@pytest.mark.parametrize("day_starts", [-1, 24])
def test_a_hub_that_makes_no_sense_is_refused(day_starts: int) -> None:
    with pytest.raises(ValueError, match="day_starts must be an hour from 0 to 23"):
        Hub("mine", TTF.timezone, day_starts, TTF.first_day)


def test_a_hub_needs_a_timezone() -> None:
    with pytest.raises(TypeError, match="timezone must be a ZoneInfo, not str"):
        Hub("mine", "Europe/Amsterdam", 6, TTF.first_day)  # type: ignore[arg-type]


def test_an_mmbtu_is_ten_therms() -> None:
    assert mmbtu_to_mwh(Decimal(1)) == therms_to_mwh(Decimal(10))


@pytest.mark.parametrize("convert", [usd_per_mmbtu_to_eur_per_mwh, eur_per_mwh_to_usd_per_mmbtu])
def test_a_price_and_a_rate_of_two_kinds_are_refused(convert: Callable[..., object]) -> None:
    for price, rate in ((Decimal(10), 1.15), (10.0, Decimal("1.15"))):
        with pytest.raises(TypeError, match="price and usd_per_eur must be a Decimal, or none"):
            convert(price, usd_per_eur=rate)


@pytest.mark.parametrize("convert", [net_to_gross_efficiency, gross_to_net_efficiency])
def test_an_efficiency_and_a_ratio_of_two_kinds_are_refused(convert: Callable[..., object]) -> None:
    for efficiency, ratio in ((Decimal("0.5"), 0.9), (0.5, Decimal("0.9"))):
        with pytest.raises(TypeError, match="efficiency and net_per_gross must be a Decimal, or none"):
            convert(efficiency, net_per_gross=ratio)


def test_the_answer_is_the_kind_of_number_that_was_given() -> None:
    assert isinstance(mwh_to_mmbtu(1), float)
    assert isinstance(mwh_to_mmbtu(Decimal(1)), Decimal)
    assert isinstance(usd_per_mmbtu_to_eur_per_mwh(10, usd_per_eur=1), float)
    assert isinstance(net_to_gross_efficiency(0.5, net_per_gross=1), float)


def test_published_gas_days_when_the_clocks_changed() -> None:
    seen = json.loads((ROOT / "observations" / "gas_days.json").read_text(encoding="utf-8"))
    for name, days in seen["days"].items():
        assert len(days) == 16
        for day, (start, end) in days.items():
            ours = getattr(delivery, name).delivery([date(day)])
            assert (ours.start, ours.end) == (instant(start), instant(end))


def test_the_spreadsheet_of_gas_hours() -> None:
    text = (ROOT / "vectors" / "gas_delivery_hours.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 3 * 6 * 19
    for row in rows:
        start, end = (instant(row[name]) for name in ("start_utc", "end_utc"))
        assert (end - start) / dt.timedelta(hours=1) == int(row["hours"])
        assert abs(int(row["hours"]) - 24 * int(row["gas_days"])) <= 1


def test_a_clock_that_moves_by_half_an_hour_is_refused() -> None:
    island = Hub("mine", ZoneInfo("Australia/Lord_Howe"), 6, first_day=dt.date(2016, 1, 1))
    with pytest.raises(ValueError, match="must be a whole number of hours"):
        island.delivery([dt.date(2026, 10, 3)])

"""Business days: the hand-worked cases in cases/calendars.json, the official lists, and mistakes put in on purpose."""

import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities import calendars
from commodities.calendars import CONVENTIONS, ENGLAND_AND_WALES, MADRID, SPAIN_NATIONAL, TARGET, Calendar

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "calendars.json").read_text(encoding="utf-8"))
OBSERVED = json.loads((ROOT / "observations" / "calendars.json").read_text(encoding="utf-8"))
SECTIONS = ("is_business_day", "add_business_days", "count_business_days", "adjust", "holidays", "refused")
EVERY_CASE = [(section, case) for section in SECTIONS for case in CASES[section]]
date = dt.date.fromisoformat


def calendar(module: Any, spec: Any) -> Any:
    """The calendar a case names, or the contract's own that it gives."""
    if isinstance(spec, dict):
        return module.Calendar("Our contract", [date(day) for day in spec["holidays"]], spec["first"], spec["last"])
    named = {
        "TARGET": module.TARGET,
        "Spain": module.SPAIN_NATIONAL,
        "Madrid": module.MADRID,
        "England and Wales": module.ENGLAND_AND_WALES,
    }
    found = named[spec[0]]
    for name in spec[1:]:
        found &= named[name]
    return found


ANSWERS: dict[str, Callable[[Any, Any], bool]] = {
    "is_business_day": lambda on, case: on.is_business_day(date(case["day"])) != case["business_day"],
    "add_business_days": lambda on, case: (
        on.add_business_days(date(case["day"]), case["business_days"]) != date(case["answer"])
    ),
    "count_business_days": lambda on, case: (
        on.count_business_days(date(case["start"]), date(case["end"])) != case["business_days"]
    ),
    "adjust": lambda on, case: any(
        on.adjust(date(case["day"]), way) != date(case[way]) for way in CONVENTIONS if way in case
    ),
    "holidays": lambda on, case: list(on.holidays(case["year"])) != [date(day) for day in case["holidays"]],
}


def wrong(module: Any, section: str, case: Any) -> bool:
    """Whether a version of the rules gets this case wrong."""
    on = calendar(module, case["calendar"])
    if section in ANSWERS:
        return ANSWERS[section](on, case)
    arguments = {key: date(value) if key in {"day", "start", "end"} else value for key, value in case.items()}
    arguments = {key: value for key, value in arguments.items() if key not in {"why", "calendar", "call"}}
    try:
        getattr(on, case["call"])(**arguments)
    except ValueError:
        return False
    return True


def failures(module: Any) -> list[str]:
    """The cases that a version of the rules gets wrong, or that make it fail."""
    found = []
    for section, case in EVERY_CASE:
        try:
            if wrong(module, section, case):
                found.append(case["why"])
        except (ValueError, TypeError, KeyError):
            found.append(case["why"])
    for case in CASES["calendar_refused"]:
        try:
            module.Calendar("Our contract", [date(day) for day in case["holidays"]], case["first"], case["last"])
            found.append(case["why"])
        except ValueError:
            pass
    return found


@pytest.mark.parametrize(("section", "case"), EVERY_CASE, ids=[case["why"] for _, case in EVERY_CASE])
def test_case(section: str, case: Any) -> None:
    assert not wrong(calendars, section, case)


@pytest.mark.parametrize("case", CASES["calendar_refused"], ids=lambda case: case["why"])
def test_calendar_refused(case: Any) -> None:
    with pytest.raises(ValueError, match=r"outside|before|once"):
        Calendar("Our contract", [date(day) for day in case["holidays"]], case["first"], case["last"])


# What the mistake is: the code to replace, and what to put there instead.
MISTAKES = {
    "Saturday a business day": [("day.weekday() < SATURDAY", "day.weekday() <= SATURDAY")],
    "the start counted": [("for n in range(1, (end - start).days + 1)", "for n in range((end - start).days + 1)")],
    "the end not counted": [("for n in range(1, (end - start).days + 1)", "for n in range(1, (end - start).days)")],
    "the start counted when adding": [
        (
            "day += step\n            left -= self.is_business_day(day)",
            "left -= self.is_business_day(day)\n            day += step",
        )
    ],
    "zero business days as the day itself": [('raise ValueError("0 business days', 'return day  # ("0 business days')],
    "an end before its start as nothing": [("if end < start:", "if end < start and False:")],
    "Good Friday a day early": [('easter - 2 * ONE_DAY: "Good Friday"', 'easter - 3 * ONE_DAY: "Good Friday"')],
    "Easter Monday on the Sunday": [('easter + ONE_DAY: "Easter Monday"', 'easter: "Easter Monday"')],
    "TARGET closed on Holy Thursday": [
        ('easter - 2 * ONE_DAY: "Good Friday",', 'easter - 2 * ONE_DAY: "Good Friday", easter - 3 * ONE_DAY: "x",')
    ],
    "Christmas Eve, not 26 December": [
        ('dt.date(year, 12, 26): "26 December"', 'dt.date(year, 12, 24): "26 December"')
    ],
    "TARGET moving a holiday off a weekend": [
        ('dt.date(year, 12, 26): "26 December",', 'dt.date(year, 12, 26): "26 December", dt.date(year, 12, 28): "x",')
    ],
    "modified following never goes back": [('if convention == "following" or moved.month == day.month:', "if True:")],
    "modified preceding never goes forward": [
        ('if convention == "preceding" or moved.month == day.month:', "if True:")
    ],
    "modified conventions swapped": [
        (
            'if convention in {"following", "modified following"}:',
            'if convention in {"following", "modified preceding"}:',
        )
    ],
    "together, the longer years": [("min(self._last, other._last)", "max(self._last, other._last)")],
    "together, only the first's holidays": [
        ("for day, name in other._holidays.items():", "for day, name in {}.items():")
    ],
    "a start outside the years kept when adding": [
        (
            'require_int(business_days, "business_days")\n        self._require_year(day.year)',
            'require_int(business_days, "business_days")',
        )
    ],
    "a start outside the years kept when counting": [("        self._require_year(start.year)\n", "")],
    "no last year": [("if not self._first <= year <= self._last:", "if year < self._first:")],
    "no first year": [("if not self._first <= year <= self._last:", "if year > self._last:")],
    "a contract's holiday outside its years kept": [("if not first <= day.year <= last:", "if False:")],
    "Madrid without La Almudena 2027": [("2027-11-09 Fiesta local\n", "")],
    "Boxing Day 2026 left on the Saturday": [
        ("2026-12-28 Boxing Day, substitute day", "2026-12-26 Boxing Day, substitute day")
    ],
    "Spain with Holy Thursday": [
        (
            "2027-01-06 Epifanía del Señor\n2027-03-26 Viernes Santo",
            "2027-01-06 Epifanía del Señor\n2027-03-25 Jueves Santo\n2027-03-26 Viernes Santo",
        )
    ],
    "Madrid without its own Saint Joseph's Day": [("2027-03-19 San José\n", "")],
}


def test_the_rules_as_written_pass() -> None:
    assert failures(calendars) == []


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(calendars, MISTAKES[mistake]))


def listed(on: Calendar) -> list[list[str]]:
    return [[str(day), name] for year in range(on.first, on.last + 1) for day, name in on.holidays(year).items()]


def test_the_lists_are_as_published() -> None:
    """What tools/check_calendars.py read from gov.uk, the BOE and the BOCM, so that no test needs the network."""
    assert listed(ENGLAND_AND_WALES) == OBSERVED["england_and_wales"]["holidays"]
    assert listed(SPAIN_NATIONAL) == OBSERVED["spain"]["national"]
    assert listed(MADRID) == OBSERVED["spain"]["madrid"]


def carter_easter(year: int) -> dt.date:
    """Easter Sunday by Carter's method, a different one from the library's, good from 1900 to 2099."""
    days = 225 - 11 * (year % 19)
    while days > 50:
        days -= 30
    if days > 48:
        days -= 1
    days += 7 - (year + year // 4 + days + 1) % 7
    return dt.date(year, 3, days) if days < 32 else dt.date(year, 4, days - 31)


def knuth_easter(year: int) -> dt.date:
    """Easter Sunday by Knuth's method (The Art of Computer Programming, 1.3.2, exercise 14), for any Gregorian year."""
    golden = year % 19 + 1
    century = year // 100 + 1
    skipped = 3 * century // 4 - 12
    moon = (8 * century + 5) // 25 - 5
    sunday = 5 * year // 4 - skipped - 10
    epact = (11 * golden + 20 + moon - skipped) % 30
    if (epact == 25 and golden > 11) or epact == 24:
        epact += 1
    full = 44 - epact
    if full < 21:
        full += 30
    full += 7 - (sunday + full) % 7
    return dt.date(year, 4, full - 31) if full > 31 else dt.date(year, 3, full)


def test_easter_by_other_methods() -> None:
    """The library's method agrees with two others, for far more years than TARGET covers."""
    for year in range(1583, 4100):
        assert calendars._easter_sunday(year) == knuth_easter(year)  # noqa: SLF001
    for year in range(1900, 2100):
        assert knuth_easter(year) == carter_easter(year)


def test_target_easter_is_as_published() -> None:
    """Good Friday and Easter Monday as Spain's and Britain's lists date them, and as another method works them out."""
    england = OBSERVED["england_and_wales"]["holidays"]
    published = {
        "Good Friday": OBSERVED["spain"]["easter"]["Viernes Santo"] + [d for d, n in england if n == "Good Friday"],
        "Easter Monday": OBSERVED["spain"]["easter"]["Lunes de Pascua"]
        + [d for d, n in england if n == "Easter Monday"],
    }
    for year in range(TARGET.first, TARGET.last + 1):
        easter = carter_easter(year)
        expected = {"Good Friday": easter - dt.timedelta(days=2), "Easter Monday": easter + dt.timedelta(days=1)}
        found = {name: day for day, name in TARGET.holidays(year).items() if name in expected}
        assert found == expected
        for name, day in found.items():
            assert str(day) in published[name], f"no published list dates {name} {year}"


def by_rule(year: int) -> set[dt.date]:
    """England and Wales by the usual rules: what a year has when no proclamation changes it."""
    easter = carter_easter(year)

    def monday(day: dt.date, weeks: int) -> dt.date:
        """The first Monday on or after `day`, so many weeks on."""
        return day + dt.timedelta(days=(7 - day.weekday()) % 7 + 7 * weeks)

    new_year = monday(dt.date(year, 1, 1), 0) if dt.date(year, 1, 1).weekday() >= 5 else dt.date(year, 1, 1)
    christmas, boxing = dt.date(year, 12, 25), dt.date(year, 12, 26)
    if christmas.weekday() >= 5:
        christmas, boxing = monday(christmas, 0), monday(christmas, 0) + dt.timedelta(days=1)
    elif boxing.weekday() == 5:
        boxing = boxing + dt.timedelta(days=2)
    return {
        new_year,
        easter - dt.timedelta(days=2),
        easter + dt.timedelta(days=1),
        monday(dt.date(year, 5, 1), 0),
        monday(dt.date(year, 5, 25), 0),
        monday(dt.date(year, 8, 25), 0),
        christmas,
        boxing,
    }


def test_england_and_wales_differs_from_the_rules_only_by_proclamation() -> None:
    listed_days = {day for year in range(2021, 2030) for day in ENGLAND_AND_WALES.holidays(year)}
    ruled = {day for year in range(2021, 2030) for day in by_rule(year)}
    assert listed_days - ruled == {date("2022-06-02"), date("2022-06-03"), date("2022-09-19"), date("2023-05-08")}
    assert ruled - listed_days == {date("2022-05-30")}  # the spring bank holiday, moved to 2 June for the Jubilee


def test_madrid_keeps_every_national_day_and_fourteen_in_all() -> None:
    """A Spanish worker has at most 14 holidays a year, two of them local (Estatuto de los Trabajadores, art. 37.2)."""
    for year in range(MADRID.first, MADRID.last + 1):
        madrid = MADRID.holidays(year)
        assert set(SPAIN_NATIONAL.holidays(year)) <= set(madrid)
        assert len(madrid) == 14
        assert list(madrid.values()).count("Fiesta local") == 2


def test_a_contract_calendar_keeps_names() -> None:
    ours = Calendar("Our contract", {date("2027-12-24"): "Christmas Eve"}, 2027, 2028)
    assert ours.holidays(2027) == {date("2027-12-24"): "Christmas Eve"}
    assert ours.holidays(2028) == {}
    assert (ours.name, ours.first, ours.last) == ("Our contract", 2027, 2028)
    assert repr(ours) == "<Calendar Our contract, 2027 to 2028>"
    assert Calendar("Dates only", [date("2027-12-24")], 2027, 2027).holidays(2027) == {date("2027-12-24"): "holiday"}


def test_together_keeps_both_names_once() -> None:
    both = (SPAIN_NATIONAL & TARGET).holidays(2027)
    assert both[date("2027-03-26")] == "Viernes Santo; Good Friday"
    assert both[date("2027-03-29")] == "Easter Monday"
    assert (TARGET & TARGET).holidays(2027)[date("2027-03-26")] == "Good Friday"
    assert ((MADRID & TARGET).first, (MADRID & TARGET).last) == (2019, 2027)
    assert (ENGLAND_AND_WALES & TARGET).name == "England and Wales and TARGET"


def test_refused_inputs() -> None:
    friday = dt.datetime(2027, 3, 26, tzinfo=dt.UTC)
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.is_business_day(friday)
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.add_business_days(friday, 1)
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.count_business_days(date("2027-03-25"), friday)
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.adjust(friday, "following")
    with pytest.raises(TypeError, match="an int"):
        TARGET.add_business_days(date("2027-03-26"), True)  # noqa: FBT003
    with pytest.raises(TypeError, match="an int"):
        TARGET.holidays("2027")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="not empty"):
        Calendar("", [], 2027, 2027)
    with pytest.raises(TypeError, match="an int"):
        Calendar("Our contract", [], 2027.0, 2027)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be a datetime"):
        Calendar("Our contract", "2027-12-24", 2027, 2027)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.add_business_days(friday, 0)
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.adjust(friday, "unadjusted")
    with pytest.raises(TypeError, match="must be a datetime"):
        TARGET.count_business_days(friday, date("2027-03-29"))
    with pytest.raises(TypeError, match="must be a datetime"):
        Calendar("Our contract", {friday: "Good Friday"}, 2027, 2027)
    with pytest.raises(TypeError, match="must be a datetime"):
        Calendar("Our contract", {"2027-03-26": "Good Friday"}, 2027, 2027)  # type: ignore[dict-item]
    with pytest.raises(TypeError, match="an int"):
        Calendar("Our contract", [], 2027, 2027.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be a str"):
        Calendar("Our contract", {date("2027-12-24"): 1}, 2027, 2027)
    with pytest.raises(TypeError, match="&"):
        TARGET & 3  # type: ignore[operator]
    with pytest.raises(ValueError, match="no year in common"):
        TARGET & Calendar("Our contract", [], 2030, 2031)


business_days = st.integers(1, 40)
days = st.dates(dt.date(2019, 3, 1), dt.date(2027, 10, 31))


@given(days, business_days)
def test_counting_undoes_adding(day: dt.date, n: int) -> None:
    on = MADRID & TARGET
    assert on.count_business_days(day, on.add_business_days(day, n)) == n
    earlier = on.add_business_days(day, -n)
    assert on.count_business_days(earlier, day) == n - (not on.is_business_day(day))


@given(days)
def test_adjusted_days_are_business_days(day: dt.date) -> None:
    on = MADRID & TARGET
    moved = {way: on.adjust(day, way) for way in CONVENTIONS}
    assert moved["unadjusted"] == day
    assert all(on.is_business_day(moved[way]) for way in CONVENTIONS if way != "unadjusted")
    assert moved["preceding"] <= day <= moved["following"]
    assert moved["modified following"] in {moved["following"], moved["preceding"]}
    assert moved["modified preceding"] in {moved["following"], moved["preceding"]}
    if on.is_business_day(day):
        assert set(moved.values()) == {day}

"""The comparison with Elexon must fail when Elexon's data is incomplete, not only when it disagrees."""

import datetime as dt
from typing import Any

import pytest

from commodities.power.gb import settlement_periods
from tools import check_against_elexon as check

DAY = dt.date(2026, 10, 25)


def rows(day: dt.date = DAY) -> list[dict[str, Any]]:
    return [
        {"settlementDate": str(day), "settlementPeriod": p.number, "startTime": p.start.isoformat()}
        for p in settlement_periods(day)
    ]


def moved(row: dict[str, Any], **change: Any) -> dict[str, Any]:
    return {**row, **change}


BROKEN = {
    "missing": rows()[:-1],
    "not expected": [*rows(), moved(rows()[0], settlementPeriod=51)],
    "published more than once": [*rows(), rows()[4]],
    "at another time": [moved(rows()[0], startTime="2026-10-25T00:00:00Z"), *rows()[1:]],
    "filed under another day": [moved(rows()[0], settlementDate="2026-10-24"), *rows()[1:]],
}


@pytest.mark.parametrize("what", BROKEN)
def test_each_difference_is_a_problem(what: str) -> None:
    assert check.problems(DAY, rows()) == []
    assert [p.split(": ")[1] for p in check.problems(DAY, BROKEN[what])] == [what]


def test_a_day_with_no_rows_is_a_problem() -> None:
    assert check.problems(DAY, [])


def test_the_known_gap_is_allowed_and_nothing_else_that_day() -> None:
    day = dt.date(2019, 1, 1)
    without_23 = [r for r in rows(day) if r["settlementPeriod"] != 23]
    assert check.problems(day, without_23) == []
    assert check.problems(day, without_23[1:])
    assert check.problems(day, rows(day))  # Elexon has filled the gap: take it off the list


@pytest.mark.parametrize(("answer", "code"), [(rows(), 0), (BROKEN["missing"], 1)])
def test_exit_status(monkeypatch: pytest.MonkeyPatch, answer: list[dict[str, Any]], code: int) -> None:
    monkeypatch.setattr(check, "days_of", lambda _year: [DAY])
    monkeypatch.setattr(check, "published", lambda _day: answer)
    monkeypatch.setattr("sys.argv", ["check", "2026", "2026"])
    assert check.main() == code

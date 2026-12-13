"""The answers worked out by hand in cases/, which the library never writes."""

import datetime as dt
import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from commodities.gas.gb import (
    GasDay,
    gbp_per_mwh_to_pence_per_therm,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    therms_to_mwh,
)
from commodities.power.gb import SettlementPeriod, mw_to_mwh, period_count

CASES = json.loads((Path(__file__).resolve().parent.parent / "cases" / "gb.json").read_text(encoding="utf-8"))
date, instant = dt.date.fromisoformat, dt.datetime.fromisoformat


def cases(name: str) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("case", CASES[name], ids=lambda c: str(c.get("why", c)))


@cases("period_count")
def test_period_count(case: Any) -> None:
    assert period_count(date(case["settlement_date"])) == case["periods"]


@cases("period_start_and_end")
def test_period_start_and_end(case: Any) -> None:
    period = SettlementPeriod(date(case["settlement_date"]), case["number"])
    assert (period.start, period.end) == (instant(case["start"]), instant(case["end"]))


@cases("period_refused")
def test_period_refused(case: Any) -> None:
    with pytest.raises(ValueError):
        SettlementPeriod(date(case["settlement_date"]), case["number"])


@cases("period_containing")
def test_period_containing(case: Any) -> None:
    expected = SettlementPeriod(date(case["settlement_date"]), case["number"])
    assert SettlementPeriod.containing(instant(case["instant"])) == expected


@cases("local_time_refused")
@pytest.mark.parametrize("fold", [0, 1])
@pytest.mark.parametrize("containing", [SettlementPeriod.containing, GasDay.containing])
def test_local_time_refused(case: Any, fold: int, containing: Callable[[dt.datetime], object]) -> None:
    zone = ZoneInfo(case["timezone"]) if case["timezone"] else None
    with pytest.raises(ValueError):
        containing(instant(case["local_time"]).replace(tzinfo=zone, fold=fold))


@cases("mw_to_mwh")
def test_mw_to_mwh(case: Any) -> None:
    assert mw_to_mwh(Decimal(case["mw"]), case["periods"]) == Decimal(case["mwh"])


@cases("gas_day")
def test_gas_day(case: Any) -> None:
    day = GasDay(date(case["date"]))
    assert (day.start, day.end, day.hours) == (instant(case["start"]), instant(case["end"]), case["hours"])


@cases("gas_day_containing")
def test_gas_day_containing(case: Any) -> None:
    assert GasDay.containing(instant(case["instant"])) == GasDay(date(case["date"]))


@cases("gas_day_refused")
def test_gas_day_refused(case: Any) -> None:
    with pytest.raises(ValueError):
        GasDay(date(case["date"])) if "date" in case else GasDay.containing(instant(case["instant"]))


@cases("therms_to_mwh")
def test_therms_to_mwh(case: Any) -> None:
    assert therms_to_mwh(Decimal(case["therms"])) == Decimal(case["mwh"])
    assert mwh_to_therms(Decimal(case["mwh"])) == Decimal(case["therms"])


@cases("pence_per_therm_to_gbp_per_mwh")
def test_price(case: Any) -> None:
    price, answer, within = Decimal(case["price"]), Decimal(case["answer"]), Decimal(case["within"])
    assert abs(pence_per_therm_to_gbp_per_mwh(price) - answer) <= within
    assert abs(pence_per_therm_to_gbp_per_mwh(float(price)) - float(answer)) <= float(within)


CONVERSIONS: list[Callable[[Any], object]] = [
    therms_to_mwh,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    gbp_per_mwh_to_pence_per_therm,
    mw_to_mwh,
]


@pytest.mark.parametrize("convert", CONVERSIONS)
@pytest.mark.parametrize("bad", CASES["number_refused"])
def test_number_refused(convert: Callable[[Any], object], bad: str) -> None:
    for value in [True] if bad == "true" else [float(bad), Decimal(bad)]:
        with pytest.raises((TypeError, ValueError)):
            convert(value)

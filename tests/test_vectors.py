"""The published vectors, read the way another language would read them."""

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from commodities.gas.gb import GasDay, pence_per_therm_to_gbp_per_mwh, therms_to_mwh
from commodities.power.gb import SettlementPeriod, period_count

VECTORS = Path(__file__).resolve().parent.parent / "vectors"


def load(name: str) -> Any:
    return json.loads((VECTORS / f"{name}.json").read_text(encoding="utf-8"))


def test_settlement_periods() -> None:
    data = load("gb_settlement_periods")
    assert sorted({d["period_count"] for d in data["days"]}) == [46, 48, 50]
    for day in data["days"]:
        date = dt.date.fromisoformat(day["settlement_date"])
        assert day["period_count"] == period_count(date) == len(day["periods"])
        for number, start, end in day["periods"]:
            period = SettlementPeriod.containing(dt.datetime.fromisoformat(start))
            assert (period.settlement_date, period.number) == (date, number)
            assert period.end == dt.datetime.fromisoformat(end)
    for bad in data["invalid"]:
        with pytest.raises(ValueError, match="has settlement periods 1 to"):
            SettlementPeriod(dt.date.fromisoformat(bad["settlement_date"]), bad["number"])


def test_gas_days() -> None:
    data = load("gb_gas_days")
    assert sorted({d["hours"] for d in data["gas_days"]}) == [23, 24, 25]
    for day in data["gas_days"]:
        gas_day = GasDay(dt.date.fromisoformat(day["date"]))
        assert gas_day.start == dt.datetime.fromisoformat(day["start"])
        assert gas_day.end == dt.datetime.fromisoformat(day["end"])
        assert gas_day.hours == day["hours"]


def test_units() -> None:
    data = load("gas_units")
    for therms, mwh in data["therms_to_mwh"]:
        assert therms_to_mwh(Decimal(therms)) == Decimal(mwh)
    for pence, pounds in data["pence_per_therm_to_gbp_per_mwh"]:
        assert round(pence_per_therm_to_gbp_per_mwh(Decimal(pence)), 10) == Decimal(pounds)

import datetime as dt
from decimal import Decimal

import pytest

from commodities.gas.gb import (
    MWH_PER_THERM,
    GasDay,
    gbp_per_mwh_to_pence_per_therm,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    therms_to_mwh,
)
from commodities.power.gb import period_count


@pytest.mark.parametrize(
    ("day", "start", "hours"),
    [
        ("2026-01-15", "2026-01-15T05:00:00+00:00", 24),
        ("2026-07-01", "2026-07-01T04:00:00+00:00", 24),
        ("2026-03-28", "2026-03-28T05:00:00+00:00", 23),
        ("2026-03-29", "2026-03-29T04:00:00+00:00", 24),
        ("2026-10-24", "2026-10-24T04:00:00+00:00", 25),
        ("2026-10-25", "2026-10-25T05:00:00+00:00", 24),
        ("2015-10-01", "2015-10-01T04:00:00+00:00", 24),
    ],
)
def test_gas_day(day: str, start: str, hours: int) -> None:
    gas_day = GasDay(dt.date.fromisoformat(day))
    assert (gas_day.start.isoformat(), gas_day.hours) == (start, hours)
    assert GasDay.containing(gas_day.start) == gas_day
    assert GasDay.containing(gas_day.end - dt.timedelta(seconds=1)) == gas_day
    assert GasDay.containing(gas_day.end).date == gas_day.date + dt.timedelta(days=1)


def test_the_short_gas_day_is_the_saturday_and_the_short_power_day_the_sunday() -> None:
    saturday, sunday = dt.date(2026, 3, 28), dt.date(2026, 3, 29)
    assert (GasDay(saturday).hours, GasDay(sunday).hours) == (23, 24)
    assert (period_count(saturday), period_count(sunday)) == (48, 46)


def test_refusals() -> None:
    with pytest.raises(ValueError, match="06:00"):
        GasDay(dt.date(2015, 9, 30))
    with pytest.raises(ValueError, match="06:00"):
        GasDay.containing(dt.datetime(2015, 10, 1, 3, 59, tzinfo=dt.UTC))
    with pytest.raises(ValueError, match="no timezone"):
        GasDay.containing(dt.datetime(2026, 1, 1))  # noqa: DTZ001


def test_the_therm_is_the_legal_one() -> None:
    assert Decimal("105.505585257348") == MWH_PER_THERM * 3600
    assert therms_to_mwh(Decimal(1000)) == Decimal("29.30710701593")


def test_prices() -> None:
    # 70p a therm: 0.70 / 0.0293071... = 23.885
    assert round(pence_per_therm_to_gbp_per_mwh(Decimal(70)), 3) == Decimal("23.885")
    assert pence_per_therm_to_gbp_per_mwh(100) == pytest.approx(34.1214, abs=1e-4)


@pytest.mark.parametrize("value", [Decimal("12.34"), Decimal(0), Decimal(-5), 12.34, 7])
def test_each_conversion_undoes_the_other(value: float | Decimal) -> None:
    assert float(mwh_to_therms(therms_to_mwh(value))) == pytest.approx(float(value))
    assert float(gbp_per_mwh_to_pence_per_therm(pence_per_therm_to_gbp_per_mwh(value))) == pytest.approx(float(value))
    assert isinstance(therms_to_mwh(value), Decimal if isinstance(value, Decimal) else float)

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from commodities.power.gb import TIMEZONE, SettlementPeriod, mw_to_mwh, period_count, settlement_periods
from commodities.power.gb.balancing import BidOffer

SPRING = dt.date(2026, 3, 29)
AUTUMN = dt.date(2026, 10, 25)


def utc(*args: int) -> dt.datetime:
    return dt.datetime(*args, tzinfo=dt.UTC)  # type: ignore[misc,arg-type]


@pytest.mark.parametrize(
    ("day", "count"), [(SPRING, 46), (AUTUMN, 50), (dt.date(2026, 1, 1), 48), (dt.date(2026, 7, 1), 48)]
)
def test_period_count(day: dt.date, count: int) -> None:
    assert period_count(day) == count
    assert [p.number for p in settlement_periods(day)] == list(range(1, count + 1))


# Worked by hand from the clock, not from the code.
@pytest.mark.parametrize(
    ("day", "number", "start"),
    [
        (dt.date(2026, 1, 15), 1, utc(2026, 1, 15, 0, 0)),
        (dt.date(2026, 7, 1), 1, utc(2026, 6, 30, 23, 0)),  # midnight in summer is 23:00 UTC the day before
        (dt.date(2026, 7, 1), 48, utc(2026, 7, 1, 22, 30)),
        (SPRING, 2, utc(2026, 3, 29, 0, 30)),
        (SPRING, 3, utc(2026, 3, 29, 1, 0)),  # 02:00 local: the hour from 01:00 does not exist
        (SPRING, 46, utc(2026, 3, 29, 22, 30)),
        (AUTUMN, 3, utc(2026, 10, 25, 0, 0)),  # 01:00 local, the first time
        (AUTUMN, 5, utc(2026, 10, 25, 1, 0)),  # 01:00 local, the second time
        (AUTUMN, 50, utc(2026, 10, 25, 23, 30)),
    ],
)
def test_start_and_back_again(day: dt.date, number: int, start: dt.datetime) -> None:
    period = SettlementPeriod(day, number)
    assert period.start == start
    assert period.start.tzinfo is dt.UTC
    assert SettlementPeriod.containing(start) == period
    assert SettlementPeriod.containing(start + dt.timedelta(minutes=29, seconds=59)) == period
    assert SettlementPeriod.containing(period.end) == period.next() != period


def test_a_repeated_local_hour_is_two_different_periods() -> None:
    first = dt.datetime(2026, 10, 25, 1, 0, tzinfo=TIMEZONE)
    assert SettlementPeriod.containing(first).number == 3
    assert SettlementPeriod.containing(first.replace(fold=1)).number == 5
    assert [SettlementPeriod(AUTUMN, n).start_local.isoformat() for n in (3, 5)] == [
        "2026-10-25T01:00:00+01:00",
        "2026-10-25T01:00:00+00:00",
    ]


def test_any_timezone_names_the_same_period() -> None:
    berlin = dt.datetime(2026, 10, 25, 0, 30, tzinfo=ZoneInfo("Europe/Berlin"))
    assert SettlementPeriod.containing(berlin) == SettlementPeriod(dt.date(2026, 10, 24), 48)


def test_twenty_five_years_of_days_join_up_with_no_gap() -> None:
    day = dt.date(2000, 1, 1)
    period = SettlementPeriod(day, 1)
    for n in range(366 * 25):
        today = day + dt.timedelta(days=n)
        for expected in (SettlementPeriod(today, 1), SettlementPeriod(today, period_count(today))):
            assert SettlementPeriod.containing(expected.start) == expected
        assert SettlementPeriod(today, period_count(today)).next() == SettlementPeriod(today + dt.timedelta(days=1), 1)
    assert period.next().number == 2


@pytest.mark.parametrize(("day", "number"), [(SPRING, 47), (dt.date(2026, 1, 1), 49), (AUTUMN, 51), (AUTUMN, 0)])
def test_a_period_the_day_does_not_have_is_refused(day: dt.date, number: int) -> None:
    with pytest.raises(ValueError, match="has settlement periods 1 to"):
        SettlementPeriod(day, number)


def test_values_that_could_mean_two_things_are_refused() -> None:
    with pytest.raises(ValueError, match="no timezone"):
        SettlementPeriod.containing(dt.datetime(2026, 10, 25, 1, 0))  # noqa: DTZ001
    with pytest.raises(TypeError):
        SettlementPeriod(dt.datetime(2026, 10, 25, 1, 0, tzinfo=dt.UTC), 1)
    with pytest.raises(TypeError):
        SettlementPeriod(AUTUMN, number=True)
    with pytest.raises(TypeError):
        SettlementPeriod(AUTUMN, 1.0)  # type: ignore[arg-type]


def test_energy_is_the_rate_times_half_an_hour() -> None:
    assert mw_to_mwh(Decimal(2), period_count(SPRING)) == Decimal(46)
    assert mw_to_mwh(Decimal("0.1")) == Decimal("0.05")
    assert mw_to_mwh(-2, 50) == -50
    assert mw_to_mwh(Decimal(2), 0) == 0
    with pytest.raises(ValueError, match="periods"):
        mw_to_mwh(1.0, -1)


def test_wrong_kinds_of_value_are_named_in_the_error() -> None:
    with pytest.raises(TypeError, match=r"instant must be a datetime\.datetime, not date"):
        SettlementPeriod.containing(AUTUMN)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="number must be an int, not str"):
        BidOffer("1", Decimal(1), Decimal(1), Decimal(1))  # type: ignore[arg-type]

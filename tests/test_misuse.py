"""Wrong input is refused by name. Each public function is called with one wrong argument at a time."""

import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from commodities.gas.gb import GasDay
from commodities.power.delivery import EEX_GERMANY, Convention, days, efa_block, month, quarter, summer, week, year
from commodities.power.gb import SettlementPeriod, period_count
from commodities.power.gb.balancing import Acceptance, AcceptedPair, BidOffer, Ramp, cashflow, non_delivery
from commodities.power.gb.imbalance import Action, imbalance_cashflow, system_price
from commodities.power.prices import average_price, implied_price

DAY, ONE = dt.date(2026, 12, 1), Decimal(1)
PERIOD = SettlementPeriod(DAY, 20)
HOUR = EEX_GERMANY.block([DAY], 8, 9)
TIMEZONE = EEX_GERMANY.timezone

# A call that works. Every argument that is a date, a time, an int or a Decimal is then given wrong values in turn.
CALLS: list[tuple[Callable[..., Any], dict[str, Any]]] = [
    (GasDay, {"date": DAY}),
    (GasDay.containing, {"instant": PERIOD.start}),
    (SettlementPeriod, {"settlement_date": DAY, "number": 1}),
    (SettlementPeriod.containing, {"instant": PERIOD.start}),
    (period_count, {"settlement_date": DAY}),
    (Convention, {"name": "mine", "timezone": TIMEZONE, "day_starts": 0, "peak_hours": (8, 20)}),
    (EEX_GERMANY.block, {"on": [DAY], "start": 8, "end": 9}),
    (efa_block, {"on": [DAY], "number": 1}),
    (days, {"first": DAY, "last": DAY}),
    (week, {"year": 2027, "number": 1}),
    (month, {"year": 2027, "number": 1}),
    (quarter, {"year": 2027, "number": 1}),
    (summer, {"year": 2027}),
    (year, {"number": 2027}),
    (HOUR.split, {"minutes": 15}),
    (Ramp, {"start": PERIOD.start, "end": PERIOD.end, "start_mw": ONE, "end_mw": ONE}),
    (BidOffer, {"number": 1, "mw": ONE, "offer_price": ONE, "bid_price": ONE}),
    (Acceptance, {"number": 1, "ramps": (Ramp(PERIOD.start, PERIOD.end, ONE, ONE),)}),
    (AcceptedPair, {"number": 1, "offer_price": ONE, "offer_volume": ONE, "bid_price": ONE, "bid_volume": -ONE}),
    (cashflow, {"pairs": [], "loss_multiplier": ONE}),
    (
        non_delivery,
        {
            "pairs": [],
            "expected_volume": ONE,
            "metered_volume": ONE,
            "system_buy_price": ONE,
            "system_sell_price": ONE,
            "loss_multiplier": ONE,
        },
    ),
    (Action, {"unit": "A", "volume": ONE, "price": ONE, "pair": 1, "acceptance": 1, "loss_multiplier": ONE}),
    (
        system_price,
        {"settlement_date": DAY, "actions": [], "market_price": ONE, "buy_adjuster": ONE, "sell_adjuster": ONE},
    ),
    (imbalance_cashflow, {"volume": ONE, "price": ONE}),
    (average_price, {"delivery": HOUR, "prices": [(HOUR.start, ONE)], "minutes": 60}),
]
WRONG: dict[type, list[Any]] = {
    dt.date: ["2026-12-01", PERIOD.start],
    dt.datetime: ["2026-12-01T08:00Z", DAY],
    int: ["1", 1.0, True],
    Decimal: ["1", 1, 1.0],
}
MISUSES = [
    pytest.param(call, {**given, name: wrong}, id=f"{call.__qualname__}, {name}={wrong!r}")
    for call, given in CALLS
    for name, value in given.items()
    for wrong in WRONG.get(type(value), [])
]


@pytest.mark.parametrize(("call", "given"), CALLS, ids=[call.__qualname__ for call, _ in CALLS])
def test_each_call_works_before_it_is_spoiled(call: Callable[..., Any], given: dict[str, Any]) -> None:
    call(**given)


@pytest.mark.parametrize(("call", "given"), MISUSES)
def test_the_wrong_type_is_refused(call: Callable[..., Any], given: dict[str, Any]) -> None:
    with pytest.raises(TypeError, match=r"^[\w ]+ must be an? [\w.]+, not \w+$"):
        call(**given)


@pytest.mark.parametrize(
    ("call", "given"),
    [
        pytest.param(call, {**given, name: Decimal(wrong)}, id=f"{call.__qualname__}, {name}={wrong}")
        for call, given in CALLS
        for name, value in given.items()
        if type(value) is Decimal
        for wrong in ("NaN", "Infinity")
    ],
)
def test_an_amount_that_is_not_a_number_is_refused(call: Callable[..., Any], given: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be a finite number"):
        call(**given)


def test_the_first_value_that_is_too_big_or_too_small() -> None:
    for call, last in ((month, 12), (quarter, 4)):
        call(2027, last)
        for number in (0, last + 1):
            with pytest.raises(ValueError, match=f"must be 1 to {last}, not {number}"):
                call(2027, number)
    with pytest.raises(ValueError, match="end must be an hour from 0 to 24, not 25"):
        EEX_GERMANY.block([DAY], 0, 25)
    noon = Convention("mine", TIMEZONE, day_starts=12, peak_hours=(13, 20))
    assert noon.base([DAY]).start == dt.datetime(2026, 11, 30, 11, tzinfo=dt.UTC)
    with pytest.raises(ValueError, match="day_starts must be 0, or from 12 to 23, not 11"):
        Convention("mine", TIMEZONE, day_starts=11, peak_hours=(13, 20))


def test_an_implied_price_needs_numbers() -> None:
    for wrong in ("80", True, None):
        with pytest.raises(TypeError, match="price must be a number"):
            implied_price(HOUR, [(HOUR, wrong)])  # type: ignore[list-item]

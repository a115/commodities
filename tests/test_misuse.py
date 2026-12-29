"""Wrong input is refused by name. Each public function and method is called with one wrong argument at a time.

None can be left out: a test lists every public name in the library, and fails for one that is not called here.
"""

import datetime as dt
import math
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest

from commodities.calendars import TARGET, Calendar
from commodities.gas.delivery import TTF, Hub
from commodities.gas.gb import (
    GasDay,
    gbp_per_mwh_to_pence_per_therm,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    therms_to_mwh,
)
from commodities.gas.units import (
    eur_per_mwh_to_usd_per_mmbtu,
    gross_to_net_efficiency,
    mmbtu_to_mwh,
    mwh_to_mmbtu,
    net_to_gross_efficiency,
    usd_per_mmbtu_to_eur_per_mwh,
)
from commodities.power.delivery import (
    EEX_GERMANY,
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
from commodities.power.gb import SettlementPeriod, mw_to_mwh, period_count, settlement_periods
from commodities.power.gb.balancing import (
    Acceptance,
    AcceptedPair,
    BidOffer,
    Ramp,
    accepted_volumes,
    cashflow,
    non_delivery,
)
from commodities.power.gb.imbalance import Action, imbalance_cashflow, system_price
from commodities.power.prices import average_price, capture_price, capture_rate, implied_price, volume_weighted_price
from commodities.power.settlement import fixed_for_floating
from tests import public

DAY, ONE = dt.date(2026, 12, 1), Decimal(1)
PERIOD = SettlementPeriod(DAY, 20)
HOUR = EEX_GERMANY.block([DAY], 8, 9)
TIMEZONE = EEX_GERMANY.timezone

HOURLY = [(HOUR.start, 1.0)]
MONEY = [(HOUR.start, ONE)]

# A call that works. Every argument that is a date, a time or a number is then given wrong values in turn, and so is
# each part of a list. A float here is an argument that can be a float or a Decimal, and a Decimal one that must be.
CALLS: list[tuple[Callable[..., Any], dict[str, Any]]] = [
    (GasDay, {"date": DAY}),
    (GasDay.containing, {"instant": PERIOD.start}),
    (Hub, {"name": "mine", "timezone": TTF.timezone, "day_starts": 6, "first_day": DAY}),
    (TTF.delivery, {"on": [DAY]}),
    (TTF.day, {"instant": PERIOD.start}),
    (therms_to_mwh, {"therms": 1.0}),
    (mwh_to_therms, {"mwh": 1.0}),
    (pence_per_therm_to_gbp_per_mwh, {"price": 1.0}),
    (gbp_per_mwh_to_pence_per_therm, {"price": 1.0}),
    (mmbtu_to_mwh, {"mmbtu": 1.0}),
    (mwh_to_mmbtu, {"mwh": 1.0}),
    (usd_per_mmbtu_to_eur_per_mwh, {"price": 1.0, "usd_per_eur": 1.0}),
    (eur_per_mwh_to_usd_per_mmbtu, {"price": 1.0, "usd_per_eur": 1.0}),
    (net_to_gross_efficiency, {"efficiency": 1.0, "net_per_gross": 1.0}),
    (gross_to_net_efficiency, {"efficiency": 1.0, "net_per_gross": 1.0}),
    (Calendar, {"name": "mine", "holidays": [DAY], "first": 2026, "last": 2027}),
    (TARGET.holidays, {"year": 2026}),
    (TARGET.is_business_day, {"day": DAY}),
    (TARGET.add_business_days, {"day": DAY, "business_days": 1}),
    (TARGET.count_business_days, {"start": DAY, "end": DAY}),
    (TARGET.adjust, {"day": DAY, "convention": "following"}),
    (SettlementPeriod, {"settlement_date": DAY, "number": 1}),
    (SettlementPeriod.containing, {"instant": PERIOD.start}),
    (PERIOD.next, {}),
    (period_count, {"settlement_date": DAY}),
    (settlement_periods, {"settlement_date": DAY}),
    (mw_to_mwh, {"mw": 1.0, "periods": 1}),
    (Convention, {"name": "mine", "timezone": TIMEZONE, "day_starts": 0, "peak_hours": (8, 20)}),
    (EEX_GERMANY.block, {"on": [DAY], "start": 8, "end": 9}),
    (EEX_GERMANY.base, {"on": [DAY]}),
    (EEX_GERMANY.peak, {"on": [DAY]}),
    (EEX_GERMANY.mon_sun_peak, {"on": [DAY]}),
    (EEX_GERMANY.offpeak, {"on": [DAY]}),
    (efa_block, {"on": [DAY], "number": 1}),
    (days, {"first": DAY, "last": DAY}),
    (week, {"year": 2027, "number": 1}),
    (weekend, {"year": 2027, "number": 1}),
    (month, {"year": 2027, "number": 1}),
    (quarter, {"year": 2027, "number": 1}),
    (summer, {"year": 2027}),
    (winter, {"year": 2027}),
    (year, {"number": 2027}),
    (HOUR.split, {"minutes": 15}),
    (HOUR.mwh, {"mw": 1.0}),
    (HOUR.overlap, {"other": HOUR}),
    (Delivery, {"intervals": (Interval(HOUR.start, HOUR.end),)}),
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
    (
        accepted_volumes,
        {"period": PERIOD, "plan": [Ramp(PERIOD.start, PERIOD.end, ONE, ONE)], "pairs": [], "acceptances": []},
    ),
    (average_price, {"delivery": HOUR, "prices": HOURLY, "minutes": 60}),
    (volume_weighted_price, {"delivery": HOUR, "prices": HOURLY, "volumes": HOURLY, "minutes": 60}),
    (capture_price, {"delivery": HOUR, "prices": HOURLY, "generation": HOURLY, "minutes": 60}),
    (capture_rate, {"delivery": HOUR, "prices": HOURLY, "generation": HOURLY, "minutes": 60}),
    (implied_price, {"target": HOUR, "known": [(HOUR, 1.0)]}),
    (
        fixed_for_floating,
        {"delivery": HOUR, "prices": MONEY, "volumes": MONEY, "strike": ONE, "minutes": 60},
    ),
]
WRONG: dict[type, list[Any]] = {
    dt.date: ["2026-12-01", PERIOD.start],
    dt.datetime: ["2026-12-01T08:00Z", DAY],
    int: ["1", 1.0, True],
    float: ["1", True, None],
    Decimal: ["1", 1, 1.0],
}
NOT_FINITE: dict[type, list[Any]] = {
    Decimal: [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")],
    float: [math.nan, math.inf, -math.inf],
}


def spoiled(value: object, wrong: dict[type, list[Any]]) -> Iterator[Any]:
    """The value with one part of it replaced: itself, or any part of a list or a tuple, however deep."""
    yield from wrong.get(type(value), [])
    if type(value) in {list, tuple}:
        assert isinstance(value, (list, tuple))
        for place, part in enumerate(value):
            for bad in spoiled(part, wrong):
                yield type(value)([*value[:place], bad, *value[place + 1 :]])


def misuses(wrong: dict[type, list[Any]]) -> list[Any]:
    return [
        pytest.param(call, {**given, name: bad}, id=f"{call.__qualname__}, {name}={bad!r}")
        for call, given in CALLS
        for name, value in given.items()
        for bad in spoiled(value, wrong)
    ]


# Only the library makes these, so there is no input to spoil. `test_values.py` checks that they can't be changed.
RESULTS = {
    "AcceptedLine",
    "AcceptedVolumes",
    "Interval",
    "NonDelivery",
    "NonDeliveryLine",
    "PricedAction",
    "Settlement",
    "SystemPrice",
}


def test_every_public_function_is_called_here() -> None:
    assert {call.__qualname__ for call, _ in CALLS} | RESULTS == public.callables()


@pytest.mark.parametrize(("call", "given"), CALLS, ids=[call.__qualname__ for call, _ in CALLS])
def test_each_call_works_before_it_is_spoiled(call: Callable[..., Any], given: dict[str, Any]) -> None:
    call(**given)


@pytest.mark.parametrize(("call", "given"), misuses(WRONG))
def test_the_wrong_type_is_refused(call: Callable[..., Any], given: dict[str, Any]) -> None:
    with pytest.raises(TypeError, match=r"^[\w ]+ must be an? [\w.]+, not \w+$"):
        call(**given)


@pytest.mark.parametrize(("call", "given"), misuses(NOT_FINITE))
def test_an_amount_that_is_not_a_number_is_refused(call: Callable[..., Any], given: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be a finite number"):
        call(**given)


@pytest.mark.parametrize(
    ("call", "given", "name"),
    [
        pytest.param(call, {**given, name: bad}, name, id=f"{call.__qualname__}, {name}={bad!r}")
        for call, given in CALLS
        for name, value in given.items()
        if type(value) in {float, Decimal}
        for bad in ("1", type(value)("NaN"))
    ],
)
def test_the_error_says_which_number_was_wrong(call: Callable[..., Any], given: dict[str, Any], name: str) -> None:
    with pytest.raises((TypeError, ValueError), match=f"^{name} must be"):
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

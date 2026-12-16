"""The answers worked out by hand in cases/, which the library never writes."""

import datetime as dt
import json
from collections.abc import Callable
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from commodities._numbers import to_decimal
from commodities.gas.gb import (
    GasDay,
    gbp_per_mwh_to_pence_per_therm,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    therms_to_mwh,
)
from commodities.power.gb import SettlementPeriod, mw_to_mwh, period_count
from commodities.power.gb.balancing import (
    Acceptance,
    AcceptedLine,
    AcceptedPair,
    AcceptedVolumes,
    BidOffer,
    NonDeliveryLine,
    Ramp,
    accepted_volumes,
    cashflow,
    non_delivery,
)

ZERO = Decimal(0)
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
    with pytest.raises(ValueError, match="has settlement periods 1 to"):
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
    with pytest.raises(ValueError, match="never happened" if zone else "has no timezone"):
        containing(instant(case["local_time"]).replace(tzinfo=zone, fold=fold))


@cases("mw_to_mwh")
def test_mw_to_mwh(case: Any) -> None:
    assert mw_to_mwh(Decimal(case["mw"]), case["periods"]) == Decimal(case["mwh"])


def prices(pair: int) -> tuple[Decimal, Decimal]:
    """An offer price and a bid price that no other pair has."""
    return Decimal(90 + pair), Decimal(70 + pair)


def volumes(case: Any, period: SettlementPeriod, zone: dt.tzinfo = dt.UTC) -> AcceptedVolumes:
    def at(minute: int) -> dt.datetime:
        return (period.start + dt.timedelta(minutes=minute)).astimezone(zone)

    def ramps(rows: Any) -> tuple[Ramp, ...]:
        return tuple(Ramp(at(a), at(b), Decimal(x), Decimal(y)) for a, b, x, y in rows)

    return accepted_volumes(
        period,
        plan=ramps(case["plan"]),
        pairs=[BidOffer(p["number"], Decimal(p["mw"]), *prices(p["number"])) for p in case["pairs"]],
        acceptances=[Acceptance(a["number"], ramps(a["ramps"])) for a in case["acceptances"]],
    )


ORDINARY = SettlementPeriod(date("2026-12-01"), 20)
# The clocks go back at the end of this period, so in London time it ends at the hour where it began.
CLOCKS_GO_BACK = SettlementPeriod(date("2026-10-25"), 4)
# This one runs from 00:30 to 02:00 in London time, and is still half an hour long.
CLOCKS_GO_FORWARD = SettlementPeriod(date("2026-03-29"), 2)


@cases("accepted_volumes")
@pytest.mark.parametrize("period", [ORDINARY, CLOCKS_GO_BACK, CLOCKS_GO_FORWARD])
@pytest.mark.parametrize("zone", [dt.UTC, ZoneInfo("Europe/London")])
def test_accepted_volumes(case: Any, period: SettlementPeriod, zone: dt.tzinfo) -> None:
    result = volumes(case, period, zone)
    assert list(result.lines) == [
        AcceptedLine(x["acceptance"], x["pair"], Decimal(x["offer"]), Decimal(x["bid"])) for x in case["accepted"]
    ]

    submitted = {pair["number"] for pair in case["pairs"]}
    assert [pair.number for pair in result.pairs] == sorted(submitted | {x["pair"] for x in case["accepted"]})
    for pair in result.pairs:
        mine = [x for x in case["accepted"] if x["pair"] == pair.number]
        assert pair.offer_volume == sum(Decimal(x["offer"]) for x in mine)
        assert pair.bid_volume == sum(Decimal(x["bid"]) for x in mine)
        assert (pair.offer_price, pair.bid_price) == (prices(pair.number) if pair.number in submitted else (0, 0))


# A case must be refused for its own reason, not for another one. In the order of the file.
VOLUMES_REFUSED = (
    "the plan has no ramps",
    "the plan must cover the whole period",
    "the plan must cover the whole period",
    "the plan has a gap",
    "the plan has an overlap",
    "acceptance 1 has a gap",
    "acceptance 1 has no ramps",
    "a ramp must end after it starts",
    "each acceptance must appear once",
    "each pair must appear once",
    "there is no pair 0",
    "pair 1 and its MW must have the same sign",
    "pair -1 and its MW must have the same sign",
    "pair 2 is missing",
    "pair -1 is missing",
)


@pytest.mark.parametrize(("case", "reason"), list(zip(CASES["accepted_volumes_refused"], VOLUMES_REFUSED, strict=True)))
def test_accepted_volumes_refused(case: Any, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        volumes(case, ORDINARY)


def test_an_offer_price_below_the_bid_price_is_refused() -> None:
    with pytest.raises(ValueError, match="below the bid price"):
        BidOffer(1, mw=Decimal(50), offer_price=Decimal(70), bid_price=Decimal(90))


def test_accepted_volumes_ignore_the_callers_decimal_context() -> None:
    start, end = ORDINARY.start, ORDINARY.end
    plan = [Ramp(start, end, Decimal(0), Decimal(0))]
    ramps = (Ramp(start, start + dt.timedelta(minutes=1), Decimal(20), Decimal(20)),)
    with localcontext(prec=6):
        line = accepted_volumes(ORDINARY, plan=plan, pairs=[], acceptances=[Acceptance(1, ramps)]).lines[0]
    assert str(line.offer_volume) == "0.3333333333333333333333333333"


def test_payments_ignore_the_callers_decimal_context() -> None:
    pair = AcceptedPair(1, offer_price=Decimal("98.7654"), offer_volume=Decimal("1.234567"))
    prices = {"system_buy_price": Decimal(50), "system_sell_price": Decimal(50), "loss_multiplier": Decimal("0.98765")}
    with localcontext(prec=4):
        paid = cashflow([pair], loss_multiplier=Decimal("0.98765"))
        charge = non_delivery(
            [pair, AcceptedPair(2)], expected_volume=pair.offer_volume, metered_volume=ZERO, **prices
        ).charge
    assert paid == Decimal("98.7654") * Decimal("1.234567") * Decimal("0.98765")
    assert charge == Decimal("48.7654") * Decimal("1.234567") * Decimal("0.98765")


def accepted(case: Any) -> list[AcceptedPair]:
    return [
        AcceptedPair(pair["number"], **{k: Decimal(v) for k, v in pair.items() if k != "number"})
        for pair in case["pairs"]
    ]


SETTLEMENT = ("expected_volume", "metered_volume", "system_buy_price", "system_sell_price", "loss_multiplier")


@cases("balancing")
@pytest.mark.parametrize("order", [1, -1])
def test_balancing(case: Any, order: int) -> None:
    pairs = accepted(case)[::order]
    assert cashflow(pairs, loss_multiplier=Decimal(case["loss_multiplier"])) == Decimal(case["cashflow"])
    result = non_delivery(pairs, **{name: Decimal(case[name]) for name in SETTLEMENT})
    if "undelivered" in case:
        assert list(result.lines) == [
            NonDeliveryLine(x["pair"], x["side"], Decimal(x["volume"]), Decimal(x["charge"]))
            for x in case["undelivered"]
        ]
    assert not any(line.charge.is_signed() for line in result.lines)
    assert result.charge == Decimal(case["charge"])
    for side, volume in (("offer", result.offer_volume), ("bid", result.bid_volume)):
        assert volume == to_decimal(sum((Fraction(x.volume) for x in result.lines if x.side == side), Fraction(0)))


BALANCING_REFUSED = (
    "offer volume is zero or more",
    "bid volume is zero or less",
    "each pair must appear once",
    "offer_price must be a finite number",
    "loss_multiplier must be above zero",
)


@pytest.mark.parametrize(("case", "reason"), list(zip(CASES["balancing_refused"], BALANCING_REFUSED, strict=True)))
def test_balancing_refused(case: Any, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        cashflow(accepted(case), loss_multiplier=Decimal(case["loss_multiplier"]))


def test_money_is_decimal_only() -> None:
    with pytest.raises(TypeError):
        AcceptedPair(1, offer_price=100.0, offer_volume=Decimal(1))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        cashflow([], loss_multiplier=1.0)  # type: ignore[arg-type]


@cases("gas_day")
def test_gas_day(case: Any) -> None:
    day = GasDay(date(case["date"]))
    assert (day.start, day.end, day.hours) == (instant(case["start"]), instant(case["end"]), case["hours"])


@cases("gas_day_containing")
def test_gas_day_containing(case: Any) -> None:
    assert GasDay.containing(instant(case["instant"])) == GasDay(date(case["date"]))


@cases("gas_day_refused")
def test_gas_day_refused(case: Any) -> None:
    with pytest.raises(ValueError, match="ran from 06:00"):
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
